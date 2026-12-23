"""Authorized report projections for gateway, OpenAI and Anthropic HTTP shapes."""

import base64
import hashlib
import json
import math
import time
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import anyio
import anyio.to_thread
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from inference_gateway.adapters.answers import (
    OUTCOMES,
    AnthropicPage,
    Bucket,
    CostResult,
    CustomerRequest,
    MessagesCostResult,
    MessagesUsageResult,
    NetworkCostResult,
    Page,
    RequestRecord,
    UsageResult,
)
from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.core.accounting import REALTIME, Missing, Principal, plain

# Reports run in worker threads so a large read cannot stall inference on the event loop. Their
# Python work still competes for the interpreter lock, so only this many run at once; the rest wait.
REPORT_WORKERS = 2
FILTERS = {
    "api_key_ids": "key_id",
    "user_ids": "user_id",
    "models": "model",
    "project_ids": "user_id",
    "workspace_ids": "user_id",
    "outcomes": "outcome",
}


# The reports the OpenAI SDK can call. A key sees its own user's usage.
PUBLIC_REPORTS = ("/v1/organization/usage/completions", "/v1/organization/costs")
# Served on the private port, to admin keys.
PRIVATE_REPORTS = (
    "/v1/organizations/usage_report/messages",
    "/v1/organizations/cost_report",
    "/admin/requests",
    "/admin/requests/{request_id}",
    "/admin/usage",
    "/admin/costs",
    "/admin/wholesale",
)
# Served on the private port to the customer portal, about the one customer in the path.
CUSTOMER_REPORTS = (
    "/portal/users/{user_id}/requests",
    "/portal/users/{user_id}/usage",
    "/portal/users/{user_id}/costs",
)
# The function a generated client gets for each private report, and what the report answers.
DESCRIBED: dict[str, tuple[str, type[BaseModel]]] = {
    "/v1/organizations/usage_report/messages": (
        "anthropic_usage",
        AnthropicPage[MessagesUsageResult],
    ),
    "/v1/organizations/cost_report": ("anthropic_costs", AnthropicPage[MessagesCostResult]),
    "/admin/requests": ("list_requests", Page[RequestRecord]),
    "/admin/requests/{request_id}": ("read_request", RequestRecord),
    "/admin/usage": ("read_usage", Page[Bucket[UsageResult]]),
    "/admin/costs": ("read_costs", Page[Bucket[CostResult]]),
    "/admin/wholesale": ("read_network_costs", Page[Bucket[NetworkCostResult]]),
    "/portal/users/{user_id}/requests": ("customer_requests", Page[CustomerRequest]),
    "/portal/users/{user_id}/usage": ("customer_usage", Page[Bucket[UsageResult]]),
    "/portal/users/{user_id}/costs": ("customer_costs", Page[Bucket[CostResult]]),
}


def epoch(value: str) -> float:
    try:
        result = float(value)
    except ValueError:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("Timezone required") from None
        result = parsed.timestamp()
    if not math.isfinite(result) or result < 0:
        raise ValueError("Invalid timestamp")
    return result


def iso(value: float) -> str:
    return datetime.fromtimestamp(value, UTC).isoformat().replace("+00:00", "Z")


def unmeasured(row: dict[str, Any]) -> bool:
    return all(row[c] is None for c in ("input_tokens", "seconds", "characters", "images"))


def attach_reports(app: FastAPI, ledger: SQLiteLedger, paths: tuple[str, ...]) -> None:
    """Adds reports to the public app, for a customer's own usage, or to a private API."""
    limiter: anyio.CapacityLimiter | None = None

    async def report(request: Request) -> JSONResponse:
        nonlocal limiter
        if limiter is None:
            limiter = anyio.CapacityLimiter(REPORT_WORKERS)
        # Cancellation waits for the thread, so a disconnected client still holds its slot.
        return await anyio.to_thread.run_sync(build, request, limiter=limiter)

    def build(request: Request) -> JSONResponse:
        anthropic = "/organizations/" in request.url.path
        customer: str | None = request.path_params.get("user_id")
        gateway = request.url.path.startswith(("/admin/", "/portal/"))
        costs = request.url.path.endswith(("costs", "cost_report"))
        wholesale = request.url.path.endswith("wholesale")
        key = request.headers.get("x-api-key") or request.headers.get(
            "authorization", ""
        ).removeprefix("Bearer ")
        principal = ledger.authenticate(key)

        def error(status: int, message: str) -> JSONResponse:
            kind = (
                "authentication_error"
                if status == 401
                else "permission_error"
                if status == 403
                else "invalid_request_error"
            )
            body: dict[str, Any] = {"error": {"type": kind, "message": message}}
            if anthropic:
                body["type"] = "error"
            return JSONResponse(body, status_code=status, headers={"x-should-retry": "false"})

        if principal is None:
            return error(401, "Invalid API key")
        needed = "portal" if customer else "admin" if gateway or anthropic else "reports"
        if not principal.permits(needed):
            return error(403, "Insufficient reporting permission")
        if customer:
            try:
                ledger.customer(customer)
            except Missing:
                return error(404, "Unknown user")
            # From here on this is the customer's own view, whatever the key could see.
            principal = Principal(customer, principal.key_id, frozenset({"reports"}))
        if "request_id" in request.path_params:
            row = ledger.get_request(principal, request.path_params["request_id"])
            return (
                JSONResponse(row, headers={"Cache-Control": "no-store"})
                if row
                else error(404, "Request not found")
            )
        q = request.query_params
        try:
            allowed = {
                "start_time",
                "end_time",
                "starting_at",
                "ending_at",
                "bucket_width",
                "limit",
                "page",
                "group_by",
                "group_by[]",
                "api_key_ids",
                "api_key_ids[]",
                "user_ids",
                "user_ids[]",
                "models",
                "models[]",
                "project_ids",
                "project_ids[]",
                "workspace_ids",
                "workspace_ids[]",
                "outcomes",
                "outcomes[]",
            }
            listing = request.url.path.endswith("/requests")
            if listing:
                allowed.add("order")
            if set(q) - allowed:
                raise ValueError("Unsupported report parameter")
            start_raw = q.get("start_time") or q.get("starting_at")
            if not start_raw:
                raise ValueError("Report start time is required")
            start = epoch(start_raw)
            end_raw = q.get("end_time") or q.get("ending_at")
            end = epoch(end_raw) if end_raw else float(int(time.time()) + 1)
            offset, after = 0, None
            fingerprint = hashlib.sha256(
                json.dumps(sorted((k, v) for k, v in q.multi_items() if k != "page")).encode()
            ).hexdigest()
            if q.get("page"):
                cursor = json.loads(base64.urlsafe_b64decode(q["page"]))
                if cursor["query"] != fingerprint:
                    raise ValueError("Cursor does not match query")
                end = float(cursor["end"])
                if "after" in cursor:
                    after = (float(cursor["after"][0]), str(cursor["after"][1]))
                else:
                    offset = int(cursor["offset"])
                if after is not None and not listing:
                    raise ValueError("Cursor does not match query")
            if not math.isfinite(end) or end <= start or end - start > 31 * 86400 or offset < 0:
                raise ValueError("Use a positive window of at most 31 days")
            limit = int(q.get("limit", "100"))
            if not 1 <= limit <= 1000:
                raise ValueError("Limit must be between 1 and 1000")
            filters = [
                (column, chosen)
                for query, column in FILTERS.items()
                if (chosen := q.getlist(query) + q.getlist(query + "[]"))
            ]
            group = q.getlist("group_by") + q.getlist("group_by[]")
            dimensions = {
                "api_key_id": "key_id",
                "user_id": "user_id",
                "project_id": "user_id",
                "workspace_id": "user_id",
                "model": "model",
                "outcome": "outcome",
                "description": "model",
                "line_item": "model",
            }
            supported = (
                set(dimensions)
                if gateway
                else (
                    {"workspace_id", "description"}
                    if anthropic and costs
                    else {"api_key_id", "workspace_id", "model"}
                    if anthropic
                    else {"api_key_id", "user_id", "project_id", "line_item"}
                    if costs
                    else {"api_key_id", "user_id", "project_id", "model"}
                )
            )
            if set(group) - supported or len(group) != len(set(group)):
                raise ValueError("Unsupported grouping")
            cursor_after: list[Any] | None = None
            if listing:
                order = q.get("order", "asc")
                if order not in ("asc", "desc"):
                    raise ValueError("Unsupported order")
                # Read one page past the limit to learn whether another page exists.
                rows = ledger.rows(
                    principal,
                    start,
                    end,
                    filters=filters,
                    after=after,
                    offset=offset,
                    limit=limit + 1,
                    newest_first=order == "desc",
                )
                more = len(rows) > limit
                selected = rows[:limit]
                if more:
                    cursor_after = [selected[-1]["created"], selected[-1]["id"]]
                if customer:
                    selected = [
                        {name: row[name] for name in CustomerRequest.model_fields}
                        for row in selected
                    ]
            else:
                width = q.get("bucket_width", "1d")
                sizes = {"1m": 60, "1h": 3600, "1d": 86400}
                if width not in sizes or (costs and width != "1d"):
                    raise ValueError("Unsupported bucket width")
                seconds = sizes[width]
                total = math.ceil((end - start) / seconds)
                if total > 10000:
                    raise ValueError("Too many buckets; use a larger bucket width")
                first, last = offset, min(total, offset + limit)
                # Read only this page's buckets, with one bucket of margin on each side, and keep
                # rows by computed bucket index so a page boundary assigns rows exactly as before.
                rows = (
                    ledger.rows(
                        principal,
                        max(start, start + (first - 1) * seconds),
                        min(end, start + (last + 1) * seconds),
                        filters=filters,
                    )
                    if first < last
                    else []
                )
                buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)
                for row in rows:
                    index = int((row["created"] - start) // seconds)
                    if first <= index < last:
                        buckets[index].append(row)
                selected = []
                for index in range(first, last):
                    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
                    for row in buckets[index]:
                        currency = (
                            row.get("wholesale_currency")
                            if wholesale
                            else row["currency"]
                            if costs
                            else None
                        )
                        groups[(*(row[dimensions[g]] for g in group), currency)].append(row)
                    results: list[dict[str, Any]] = []
                    for values, members in sorted(groups.items(), key=lambda item: str(item[0])):
                        result: dict[str, Any] = dict(zip(group, values, strict=False))
                        if costs or wholesale:
                            field = "wholesale_amount" if wholesale else "retail_amount"
                            known = [Decimal(r[field]) for r in members if r.get(field) is not None]
                            amount = sum(known, Decimal(0))
                            if not known and not gateway:
                                # Provider monetary results cannot represent an unknown charge.
                                continue
                            if gateway:
                                result.update(
                                    amount=plain(amount) if known else None, currency=values[-1]
                                )
                            elif anthropic:
                                if values[-1] != "usd":
                                    raise ValueError("Use gateway reports for non-USD costs")
                                result.update(amount=plain(amount * 100), currency="USD")
                            else:
                                result.update(
                                    object="organization.costs.result",
                                    amount={"value": float(amount), "currency": values[-1]},
                                )
                            result["gateway_unresolved_requests"] = sum(
                                (
                                    r["billing_status"] == "pending"
                                    if costs
                                    else r.get(field) is None
                                )
                                for r in members
                            )
                            if wholesale:
                                result["exact_amount"] = plain(amount) if known else None
                                comparable = [
                                    r
                                    for r in members
                                    if r["retail_amount"] is not None
                                    and r["wholesale_amount"] is not None
                                    and r["currency"] == r["wholesale_currency"]
                                ]
                                result["known_margin"] = (
                                    plain(
                                        sum(
                                            (
                                                Decimal(r["retail_amount"])
                                                - Decimal(r["wholesale_amount"])
                                                for r in comparable
                                            ),
                                            start=Decimal(0),
                                        )
                                    )
                                    if comparable
                                    else None
                                )
                                result["margin_unresolved_requests"] = len(members) - len(
                                    comparable
                                )
                                result["observations"] = [
                                    {
                                        "request_id": r["id"],
                                        "status": r["wholesale_status"],
                                        "basis": r["wholesale_basis"],
                                        "observed_at": r["reconciled"],
                                        "amount": r["wholesale_amount"],
                                        "attempts": r["attempts"],
                                    }
                                    for r in members
                                ]
                                if not known:
                                    result["amount"] = None
                        else:
                            inp = sum(r["input_tokens"] or 0 for r in members)
                            out = sum(r["output_tokens"] or 0 for r in members)
                            cached = sum(r["cached_input_tokens"] or 0 for r in members)
                            if anthropic:
                                result.update(
                                    uncached_input_tokens=inp - cached,
                                    output_tokens=out,
                                    cache_read_input_tokens=cached,
                                    cache_creation={
                                        "ephemeral_5m_input_tokens": 0,
                                        "ephemeral_1h_input_tokens": 0,
                                    },
                                )
                            else:
                                result.update(
                                    object="organization.usage.completions.result",
                                    input_tokens=inp,
                                    input_cached_tokens=cached,
                                    output_tokens=out,
                                    num_model_requests=len(members),
                                )
                                if gateway:
                                    result["session_seconds"] = sum(
                                        r["seconds"] or 0
                                        for r in members
                                        if r["protocol"] == REALTIME
                                    )
                                    result["audio_seconds"] = sum(
                                        r["seconds"] or 0
                                        for r in members
                                        if r["protocol"] != REALTIME
                                    )
                                    result["characters"] = sum(
                                        r["characters"] or 0 for r in members
                                    )
                                    result["images"] = sum(r["images"] or 0 for r in members)
                            result["gateway_unresolved_requests"] = sum(
                                unmeasured(r) for r in members
                            )
                        results.append(result)
                    unresolved = sum(
                        r["billing_status"] == "pending"
                        if costs
                        else r.get("wholesale_amount") is None
                        if wholesale
                        else unmeasured(r)
                        for r in buckets[index]
                    )
                    low, high = start + index * seconds, min(end, start + (index + 1) * seconds)
                    selected.append(
                        {
                            "starting_at": iso(low),
                            "ending_at": iso(high),
                            "results": results,
                            "gateway_unresolved_requests": unresolved,
                        }
                        if anthropic
                        else {
                            "object": "bucket",
                            "start_time": int(low),
                            "end_time": int(high),
                            "results": results,
                            "gateway_unresolved_requests": unresolved,
                        }
                    )
                more = offset + limit < total
            position = (
                {"after": cursor_after} if cursor_after is not None else {"offset": offset + limit}
            )
            token = (
                base64.urlsafe_b64encode(
                    json.dumps({"query": fingerprint, "end": end, **position}).encode()
                ).decode()
                if more
                else None
            )
            body = {"data": selected, "has_more": more, "next_page": token}
            if not anthropic:
                body["object"] = "page"
            return JSONResponse(
                body,
                headers={
                    "Cache-Control": "no-store",
                    "X-Gateway-Accounting-As-Of": iso(time.time()),
                },
            )
        except (ValueError, TypeError, KeyError, OverflowError):
            return error(
                400,
                "Invalid report query; use supported filters, cursor and a window up to 31 days",
            )

    for path in paths:
        if path not in DESCRIBED:  # The public ones are OpenAI's, and its SDK describes them.
            app.add_api_route(path, report, methods=["GET"])
            continue
        name, answer = DESCRIBED[path]
        app.add_api_route(
            path,
            report,
            methods=["GET"],
            name=name,
            response_model=answer,
            openapi_extra={"parameters": _parameters(path)},
        )


def _parameters(path: str) -> list[dict[str, Any]]:
    """The parameters worth using. A report also takes the other names that SDKs send."""

    def parameter(name: str, schema: dict[str, Any], **more: Any) -> dict[str, Any]:
        return {"name": name, "in": "query", "required": False, "schema": schema, **more}

    def several(name: str, choices: tuple[str, ...] = ()) -> dict[str, Any]:
        item = {"type": "string", "enum": list(choices)} if choices else {"type": "string"}
        return parameter(name, {"type": "array", "items": item}, style="form", explode=True)

    found = [
        parameter(name, {"type": "string", "maxLength": 200}) | {"in": "path", "required": True}
        for name in ("user_id", "request_id")
        if f"{{{name}}}" in path
    ]
    if "{request_id}" in path:
        return found
    anthropic, portal = path.startswith("/v1/"), path.startswith("/portal/")
    start, end = ("starting_at", "ending_at") if anthropic else ("start_time", "end_time")
    moment = {"type": "string", "format": "date-time"} if anthropic else {"type": "integer"}
    found += [
        parameter(start, moment) | {"required": True},
        parameter(end, moment, description="Now, unless given. At most 31 days after the start"),
        parameter("limit", {"type": "integer", "minimum": 1, "maximum": 1000, "default": 100}),
        parameter("page", {"type": "string"}, description="The `next_page` of the page before"),
        several("api_key_ids"),
        several("models"),
    ]
    if not portal:
        found.append(several("workspace_ids" if anthropic else "user_ids"))
    if not anthropic:
        found.append(several("outcomes", OUTCOMES))
    if path.endswith("/requests"):
        order = {"type": "string", "enum": ["asc", "desc"], "default": "asc"}
        return [*found, parameter("order", order, description="`desc` gives the newest first")]
    daily = path.endswith(("costs", "cost_report"))
    widths = ["1d"] if daily else ["1m", "1h", "1d"]
    found.append(parameter("bucket_width", {"type": "string", "enum": widths, "default": "1d"}))
    groups: tuple[str, ...] = ("api_key_id", "user_id", "model", "outcome")
    if portal:
        groups = ("api_key_id", "model", "outcome")
    elif anthropic and daily:
        groups = ("workspace_id", "description")
    elif anthropic:
        groups = ("api_key_id", "workspace_id", "model")
    return [*found, several("group_by", groups)]
