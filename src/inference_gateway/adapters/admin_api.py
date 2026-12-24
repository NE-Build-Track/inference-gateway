"""The operator's API: users, keys, balances, prices, requests and the change log.

It is an app of its own, served only on the private port, so no mistake in a path or a proxy can
expose it beside the public endpoints. Every route needs a key with the `admin` permission, except
the customer portal's own, which are in portal_api.py. Each change is written to the change log in
the transaction that makes it.
"""

import json
import sqlite3
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from decimal import Decimal
from importlib.metadata import version
from typing import Annotated, Any

import anyio
import anyio.to_thread
from fastapi import Depends, FastAPI, Header, Query
from pydantic import Field
from starlette.types import ASGIApp

from inference_gateway.adapters.answers import (
    AllowanceRecord,
    Balance,
    ChangeRecord,
    CreditRecord,
    Done,
    IssuedKey,
    KeyRecord,
    Listed,
    PriceRecord,
    PriceSet,
    Refused,
    RequestRecord,
    Scope,
    SupplyRecord,
    Totals,
    User,
    UserPage,
)
from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.adapters.portal_api import attach_portal
from inference_gateway.adapters.private_api import (
    Body,
    Email,
    End,
    Id,
    Most,
    Name,
    Start,
    Text,
    explain_mistakes,
    permitted,
)
from inference_gateway.adapters.reports import PRIVATE_REPORTS, attach_reports
from inference_gateway.adapters.totals import By, totals
from inference_gateway.catalog import CatalogPrice
from inference_gateway.core.accounting import Billing, Principal, email_address, plain
from inference_gateway.core.supply import Supply, SupplyUnavailable, Unconfirmed

Money = Annotated[Decimal, Field(allow_inf_nan=False)]


class NewUser(Body):
    name: Name
    email: Email | None = None
    billing: Billing = "prepaid"
    currency: str = Field(default="usd", pattern=r"^[A-Za-z]{3}$")


class UserChange(Body):
    """What is given changes. A null `email` removes the address."""

    name: Name | None = None
    email: Email | None = None
    disabled: bool | None = None
    billing: Billing | None = None


class Credit(Body):
    amount: Money
    reason: Text
    operation_id: Name


class Addition(Body):
    amount: Annotated[Decimal, Field(gt=0, le=10**9, decimal_places=6, allow_inf_nan=False)]
    operation_id: Name


class NewKey(Body):
    name: Name = "default"
    scopes: list[Scope] = Field(default=["inference"], min_length=1)
    expires: float | None = None


class NewPrice(CatalogPrice):
    model: Name


@dataclass(frozen=True)
class Operator:
    """The key that is used, and the member of staff whom its owner says is using it."""

    principal: Principal
    staff: str | None

    @property
    def key_id(self) -> str:
        return self.principal.key_id


def create_admin_app(
    ledger: SQLiteLedger, builder: ASGIApp | None = None, supply: Supply | None = None
) -> FastAPI:
    """`builder` is the engine's own API. It checks its own keys, not the gateway's."""

    def operator(
        principal: Annotated[Principal, Depends(permitted(ledger, "admin"))],
        x_staff_email: Annotated[str | None, Header()] = None,
    ) -> Operator:
        return Operator(principal, email_address(x_staff_email) if x_staff_email else None)

    Caller = Annotated[Operator, Depends(operator)]  # noqa: N806 - it names a type
    # The schema is served below, behind a key like everything else.
    app = FastAPI(
        title="Inference gateway admin API",
        version=version("inference-gateway"),
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        # A generated client names its functions after these.
        generate_unique_id_function=lambda route: route.name,
        responses={"4XX": {"model": Refused, "description": "Refused, and nothing changed"}},
    )

    explain_mistakes(app)
    adding = anyio.CapacityLimiter(1)

    def recorded(
        who: Operator, action: str, target: str | None = None, detail: dict[str, Any] | None = None
    ) -> AbstractContextManager[None]:
        return ledger.recorded(who.key_id, action, target, detail, who.staff)

    def change(who: Operator, action: str, write: Callable[..., Any], *args: Any) -> Any:
        with recorded(who, action, args[0] if args else None):
            return write(*args)

    @app.get("/admin/openapi.json")
    def read_schema(_: Caller) -> dict[str, Any]:
        return app.openapi()

    # --- Users ---

    @app.get("/admin/users")
    def list_users(
        _: Caller,
        search: Annotated[str | None, Query(max_length=254)] = None,
        balance_below: Annotated[Decimal | None, Query(allow_inf_nan=False)] = None,
        after: Annotated[str | None, Query(max_length=200)] = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 100,
        user_ids: Annotated[list[str] | None, Query(max_length=1000)] = None,
    ) -> UserPage:
        """By name. While `has_more`, send the last `id` as `after` for the next page."""
        found = ledger.users(search, balance_below, after, limit + 1, user_ids)
        return UserPage(data=[User(**u) for u in found[:limit]], has_more=len(found) > limit)

    @app.post("/admin/users", status_code=201)
    def create_user(who: Caller, body: NewUser) -> User:
        with recorded(who, "user.create"):
            user_id = ledger.create_user(body.name, body.billing, body.currency, body.email)
        return User(**ledger.user(user_id))

    @app.get("/admin/users/{user_id}")
    def read_user(_: Caller, user_id: Id) -> User:
        return User(**ledger.user(user_id))

    @app.patch("/admin/users/{user_id}")
    def change_user(who: Caller, user_id: Id, body: UserChange) -> User:
        given = body.model_dump(exclude_none=True)
        if "email" in body.model_fields_set:
            given["email"] = body.email or ""
        if not given:
            raise ValueError("Give a name, email, disabled or billing")
        # The name and the address stay out of the log: they are about a person. That the address
        # changed is in it, because whoever reads mail there can sign in as this user.
        detail = {k: v for k, v in given.items() if k not in ("name", "email")}
        if "email" in given:
            detail["email"] = "changed" if given["email"] else "removed"
        with recorded(who, "user.change", user_id, detail):
            ledger.update_user(user_id, **given)
        return User(**ledger.user(user_id))

    @app.get("/admin/users/{user_id}/balance")
    def read_balance(_: Caller, user_id: Id) -> Balance:
        return Balance.model_validate(ledger.balance(user_id))

    @app.get("/admin/users/{user_id}/credits")
    def list_credits(_: Caller, user_id: Id) -> Listed[CreditRecord]:
        ledger.user(user_id)
        return Listed(data=[CreditRecord(**row) for row in ledger.credits(user_id)])

    @app.post("/admin/users/{user_id}/credits")
    def add_credit(who: Caller, user_id: Id, body: Credit) -> Balance:
        detail = {"amount": format(body.amount, "f"), "operation_id": body.operation_id}
        with recorded(who, "credit.add", user_id, detail):
            ledger.credit(user_id, body.amount, body.reason, body.operation_id)
        return Balance.model_validate(ledger.balance(user_id))

    # --- Keys. A secret is in the answer that issues it, and nowhere else. ---

    @app.get("/admin/users/{user_id}/keys")
    def list_keys(_: Caller, user_id: Id) -> Listed[KeyRecord]:
        ledger.user(user_id)
        return Listed(
            data=[
                KeyRecord(**{**row, "scopes": json.loads(row["scopes"])})
                for row in ledger.keys(user_id)
            ]
        )

    @app.post("/admin/users/{user_id}/keys", status_code=201)
    def create_key(who: Caller, user_id: Id, body: NewKey) -> IssuedKey:
        ledger.user(user_id)
        detail = {"user_id": user_id, "scopes": sorted(set(body.scopes))}
        with recorded(who, "key.create", None, detail):
            key_id, secret = ledger.create_key(
                user_id, body.name, frozenset(body.scopes), body.expires
            )
        return IssuedKey(key_id=key_id, secret=secret)

    @app.post("/admin/keys/{key_id}/rotate", status_code=201)
    def rotate_key(who: Caller, key_id: Id) -> IssuedKey:
        new_id, secret = change(who, "key.rotate", ledger.rotate_key, key_id)
        return IssuedKey(key_id=new_id, secret=secret)

    @app.post("/admin/keys/{key_id}/revoke")
    def revoke_key(who: Caller, key_id: Id) -> Done:
        change(who, "key.revoke", ledger.revoke_key, key_id)
        return Done()

    # --- Prices ---

    @app.get("/admin/prices")
    def list_prices(_: Caller) -> Listed[PriceRecord]:
        return Listed(data=[PriceRecord(**row) for row in ledger.prices()])

    @app.post("/admin/prices", status_code=201)
    def set_price(who: Caller, body: NewPrice) -> PriceSet:
        price = body.of(body.model)
        with recorded(who, "price.set", price.version, {"model": price.model}):
            ledger.set_price(price)
        rates = {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(price).items()}
        return PriceSet.model_validate({**rates, "unit": price.unit})

    @app.post("/admin/prices/{version}/retire")
    def retire_price(who: Caller, version: Id) -> Done:
        change(who, "price.retire", ledger.retire_price, version)
        return Done()

    # --- Totals ---

    @app.get("/admin/totals")
    async def read_totals(
        _: Caller,
        start_time: Start,
        end_time: End = None,
        by: By = "model",
        limit: Most = 100,
    ) -> Totals:
        """Everything between two times, and its largest parts or newest days."""
        end = time.time() + 1 if end_time is None else end_time
        # Adding up holds the interpreter for a while, so only one such call runs at a time.
        return await anyio.to_thread.run_sync(
            totals, ledger, start_time, end, by, limit, limiter=adding
        )

    # --- Requests. Listing them, and the other reports, is in reports.py. ---

    @app.post("/admin/requests/{request_id}/adjustments")
    def adjust_request(who: Caller, request_id: Id, body: Credit) -> RequestRecord:
        detail = {"amount": format(body.amount, "f"), "operation_id": body.operation_id}
        with recorded(who, "request.adjust", request_id, detail):
            ledger.adjustment(request_id, body.amount, body.reason, body.operation_id)
        row = ledger.get_request(who.principal, request_id)
        assert row is not None
        return RequestRecord(**row)

    @app.post("/admin/requests/{request_id}/reconcile")
    def reconcile_request(who: Caller, request_id: Id) -> Done:
        change(who, "request.reconcile", ledger.retry_reconciliation, request_id)
        return Done()

    # --- The network's side ---

    def network() -> Supply:
        if supply is None:
            raise SupplyUnavailable("This gateway's backend has no allowance and no runners")
        return supply

    @app.get("/admin/allowance")
    async def read_allowance(_: Caller) -> AllowanceRecord:
        found = await network().allowance()
        amounts = {"granted": found.granted, "spent": found.spent, "available": found.available}
        return AllowanceRecord(
            status=found.status,
            currency=found.currency,
            warn_below=plain(found.warn_below),
            low=found.low,
            **{name: None if value is None else plain(value) for name, value in amounts.items()},
        )

    @app.post("/admin/allowance/additions")
    async def add_to_allowance(who: Caller, body: Addition) -> Done:
        """Adds what is left of the grant to the allowance. A success is in the change log too.
        After any other answer, repeat the call with the same operation ID: it adds once."""
        await network().add(body.amount, body.operation_id)

        def log() -> None:
            detail = {"amount": plain(body.amount), "operation_id": body.operation_id}
            with recorded(who, "allowance.add", None, detail):
                ledger.note("allowance.add", body.operation_id)

        try:
            await anyio.to_thread.run_sync(log)
        except sqlite3.OperationalError:
            raise Unconfirmed(
                "The amount was added, but the change log can't be written right now. "
                "Send it again unchanged: the amount is added once"
            ) from None
        return Done()

    @app.get("/admin/runners")
    async def list_runners(_: Caller) -> SupplyRecord:
        found = network().found()
        return SupplyRecord.model_validate(
            {
                "fresh": found.fresh,
                "observed": found.observed,
                "data": [
                    {
                        **asdict(model),
                        "runners": [
                            {
                                **asdict(runner),
                                "price_usd": None
                                if runner.price_usd is None
                                else plain(runner.price_usd),
                            }
                            for runner in model.runners
                        ],
                    }
                    for model in found.models
                ],
            }
        )

    @app.get("/admin/audit")
    def list_changes(
        _: Caller,
        limit: Annotated[int, Query(ge=1, le=1000)] = 100,
        before: Annotated[int | None, Query(ge=1)] = None,
    ) -> Listed[ChangeRecord]:
        """Newest first. For the next page, send the last `id` as `before`."""
        return Listed(data=[ChangeRecord(**row) for row in ledger.changes(limit, before)])

    attach_reports(app, ledger, PRIVATE_REPORTS)
    attach_portal(app, ledger)
    if builder is not None:
        app.mount("/builder", builder)
    return app
