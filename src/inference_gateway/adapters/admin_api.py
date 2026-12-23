"""The operator's API: users, keys, balances, prices, requests and the change log.

It is an app of its own, served only on the private port, so no mistake in a path or a proxy can
expose it beside the public endpoints. Every route needs a key with the `admin` permission. Each
change is written to the change log in the transaction that makes it.
"""

from collections.abc import Callable
from dataclasses import asdict
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp

from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.adapters.reports import PRIVATE_REPORTS, attach_reports
from inference_gateway.catalog import CatalogPrice
from inference_gateway.core.accounting import Billing, Conflict, Missing, Principal

Id = Annotated[str, Path(max_length=200)]
Text = Annotated[str, Field(min_length=1, max_length=500)]
Name = Annotated[str, Field(min_length=1, max_length=200)]
Money = Annotated[Decimal, Field(allow_inf_nan=False)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewUser(Body):
    name: Name
    billing: Billing = "prepaid"
    currency: str = Field(default="usd", pattern=r"^[A-Za-z]{3}$")


class UserChange(Body):
    name: Name | None = None
    disabled: bool | None = None
    billing: Billing | None = None


class Credit(Body):
    amount: Money
    reason: Text
    operation_id: Name


class NewKey(Body):
    name: Name = "default"
    scopes: list[Literal["inference", "reports", "admin"]] = Field(
        default=["inference"], min_length=1
    )
    expires: float | None = None


class NewPrice(CatalogPrice):
    model: Name


def _error(status: int, message: str) -> JSONResponse:
    kinds = {401: "authentication_error", 403: "permission_error", 404: "not_found_error"}
    return JSONResponse(
        {"error": {"type": kinds.get(status, "invalid_request_error"), "message": message}},
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


def create_admin_app(ledger: SQLiteLedger, builder: ASGIApp | None = None) -> FastAPI:
    """`builder` is the engine's own API. It checks its own keys, not the gateway's."""

    def operator(request: Request, response: Response) -> Principal:
        key = request.headers.get("x-api-key") or request.headers.get(
            "authorization", ""
        ).removeprefix("Bearer ")
        principal = ledger.authenticate(key)
        if principal is None:
            raise HTTPException(401, "Invalid API key")
        if not principal.permits("admin"):
            raise HTTPException(403, "This API needs a key with the admin permission")
        response.headers["Cache-Control"] = "no-store"
        return principal

    Operator = Annotated[Principal, Depends(operator)]  # noqa: N806 - it names a type
    # The schema is served below, behind a key like everything else.
    app = FastAPI(
        title="Inference gateway admin API", openapi_url=None, docs_url=None, redoc_url=None
    )

    @app.exception_handler(HTTPException)
    async def refused(_: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Names the setting and the rule, and never repeats the value.
        return _error(
            400,
            "; ".join(
                f"{'.'.join(str(part) for part in e['loc'][1:]) or 'body'}: {e['msg']}"
                for e in exc.errors()
            ),
        )

    @app.exception_handler(ValueError)
    async def rejected(_: Request, exc: ValueError) -> JSONResponse:
        # The ledger's own messages are fixed text about the request.
        status = 404 if isinstance(exc, Missing) else 409 if isinstance(exc, Conflict) else 400
        return _error(status, str(exc))

    def change(who: Principal, action: str, write: Callable[..., Any], *args: Any) -> Any:
        with ledger.recorded(who.key_id, action, args[0] if args else None):
            return write(*args)

    @app.get("/admin/openapi.json")
    def schema(_: Operator) -> dict[str, Any]:
        return app.openapi()

    # --- Users ---

    @app.get("/admin/users")
    def list_users(_: Operator) -> dict[str, Any]:
        return {"data": [_user(u) for u in ledger.users()]}

    @app.post("/admin/users", status_code=201)
    def create_user(who: Operator, body: NewUser) -> dict[str, Any]:
        with ledger.recorded(who.key_id, "user.create"):
            user_id = ledger.create_user(body.name, body.billing, body.currency)
        return _user(ledger.user(user_id))

    @app.get("/admin/users/{user_id}")
    def read_user(_: Operator, user_id: Id) -> dict[str, Any]:
        return _user(ledger.user(user_id))

    @app.patch("/admin/users/{user_id}")
    def change_user(who: Operator, user_id: Id, body: UserChange) -> dict[str, Any]:
        given = body.model_dump(exclude_none=True)
        if not given:
            raise ValueError("Give a name, disabled or billing")
        # The name stays out of the log: it is about a person.
        shown = {k: v for k, v in given.items() if k != "name"} or None
        with ledger.recorded(who.key_id, "user.change", user_id, shown):
            ledger.update_user(user_id, **given)
        return _user(ledger.user(user_id))

    @app.get("/admin/users/{user_id}/balance")
    def balance(_: Operator, user_id: Id) -> dict[str, str]:
        return ledger.balance(user_id)

    @app.get("/admin/users/{user_id}/credits")
    def list_credits(_: Operator, user_id: Id) -> dict[str, Any]:
        ledger.user(user_id)
        return {"data": ledger.credits(user_id)}

    @app.post("/admin/users/{user_id}/credits")
    def add_credit(who: Operator, user_id: Id, body: Credit) -> dict[str, str]:
        detail = {"amount": format(body.amount, "f"), "operation_id": body.operation_id}
        with ledger.recorded(who.key_id, "credit.add", user_id, detail):
            ledger.credit(user_id, body.amount, body.reason, body.operation_id)
        return ledger.balance(user_id)

    # --- Keys. A secret is in the answer that issues it, and nowhere else. ---

    @app.get("/admin/users/{user_id}/keys")
    def list_keys(_: Operator, user_id: Id) -> dict[str, Any]:
        ledger.user(user_id)
        return {"data": ledger.keys(user_id)}

    @app.post("/admin/users/{user_id}/keys", status_code=201)
    def create_key(who: Operator, user_id: Id, body: NewKey) -> dict[str, str]:
        ledger.user(user_id)
        detail = {"user_id": user_id, "scopes": sorted(set(body.scopes))}
        with ledger.recorded(who.key_id, "key.create", None, detail):
            key_id, secret = ledger.create_key(
                user_id, body.name, frozenset(body.scopes), body.expires
            )
        return {"key_id": key_id, "secret": secret}

    @app.post("/admin/keys/{key_id}/rotate", status_code=201)
    def rotate_key(who: Operator, key_id: Id) -> dict[str, str]:
        new_id, secret = change(who, "key.rotate", ledger.rotate_key, key_id)
        return {"key_id": new_id, "secret": secret}

    @app.post("/admin/keys/{key_id}/revoke")
    def revoke_key(who: Operator, key_id: Id) -> dict[str, bool]:
        change(who, "key.revoke", ledger.revoke_key, key_id)
        return {"ok": True}

    # --- Prices ---

    @app.get("/admin/prices")
    def list_prices(_: Operator) -> dict[str, Any]:
        return {"data": [{**p, "active": bool(p["active"])} for p in ledger.prices()]}

    @app.post("/admin/prices", status_code=201)
    def set_price(who: Operator, body: NewPrice) -> dict[str, Any]:
        price = body.of(body.model)
        with ledger.recorded(who.key_id, "price.set", price.version, {"model": price.model}):
            ledger.set_price(price)
        shown = {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(price).items()}
        return {**shown, "unit": price.unit, "active": True}

    @app.post("/admin/prices/{version}/retire")
    def retire_price(who: Operator, version: Id) -> dict[str, bool]:
        change(who, "price.retire", ledger.retire_price, version)
        return {"ok": True}

    # --- Requests. Listing them, and the other reports, is in reports.py. ---

    @app.post("/admin/requests/{request_id}/adjustments")
    def adjust(who: Operator, request_id: Id, body: Credit) -> dict[str, Any]:
        detail = {"amount": format(body.amount, "f"), "operation_id": body.operation_id}
        with ledger.recorded(who.key_id, "request.adjust", request_id, detail):
            ledger.adjustment(request_id, body.amount, body.reason, body.operation_id)
        row = ledger.get_request(who, request_id)
        assert row is not None
        return row

    @app.post("/admin/requests/{request_id}/reconcile")
    def reconcile(who: Operator, request_id: Id) -> dict[str, bool]:
        change(who, "request.reconcile", ledger.retry_reconciliation, request_id)
        return {"ok": True}

    @app.get("/admin/audit")
    def audit(
        _: Operator,
        limit: Annotated[int, Query(ge=1, le=1000)] = 100,
        before: Annotated[int | None, Query(ge=1)] = None,
    ) -> dict[str, Any]:
        """Newest first. For the next page, send the last `id` as `before`."""
        return {"data": ledger.changes(limit, before)}

    attach_reports(app, ledger, PRIVATE_REPORTS)
    if builder is not None:
        app.mount("/builder", builder)
    return app


def _user(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "disabled": bool(row["disabled"])}
