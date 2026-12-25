"""What the customer portal may do: one customer at a time, and never more than that customer may.

The portal is open to the internet, so its key must be worth little to a thief. These routes are the
only ones on the private port that take a key with the `portal` permission. None lists users, adds
money, sets a price, or shows what the network charged. A disabled user doesn't exist here.

On the public port, the same key calls models for one customer at a time, and that customer pays.
"""

import json
import time
from collections import defaultdict
from decimal import Decimal
from typing import Annotated, Any, Literal

import anyio
import anyio.to_thread
from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from inference_gateway.adapters.answers import Balance, CustomerTotals, Done, IssuedKey, Listed
from inference_gateway.adapters.ledger import SQLiteLedger, is_customer_key
from inference_gateway.adapters.model_catalog import charged_by
from inference_gateway.adapters.private_api import (
    NO_SUPPLY,
    Body,
    Email,
    End,
    Id,
    Most,
    Name,
    Start,
    permitted,
)
from inference_gateway.adapters.reports import CUSTOMER_REPORTS, attach_reports
from inference_gateway.adapters.totals import totals
from inference_gateway.core.accounting import Billing, Principal, Unit
from inference_gateway.core.supply import Supply, SupplyUnavailable

# Enough for any customer, and a bound on what a stolen session can create.
MOST_KEYS = 50


class Address(Body):
    email: Email


class NewCustomerKey(Body):
    name: Name = "default"
    scopes: list[Literal["inference", "reports"]] = Field(default=["inference"], min_length=1)
    expires: float | None = None


class Customer(BaseModel):
    id: str
    name: str
    email: str | None
    billing: Billing
    currency: str


class CustomerCredit(BaseModel):
    """Money added, or taken back if negative. Staff's reason, maybe a private note, is left out."""

    amount: str
    currency: str
    created: float


class CustomerKey(BaseModel):
    id: str
    name: str
    scopes: list[Literal["inference", "reports"]]
    created: float
    expires: float | None
    revoked: bool


class PriceForSale(BaseModel):
    """Decimal strings. Only the rates of the model's own unit are given."""

    model: str
    currency: str
    unit: Unit
    input_per_million: str | None = None
    cached_input_per_million: str | None = None
    output_per_million: str | None = None
    per_minute: str | None = None
    per_million_characters: str | None = None
    per_image: str | None = None


class ServedModel(BaseModel):
    """A model for sale, and what it can be used for now: names such as `chat_completions`. None
    while no runner that serves it is found."""

    model: str
    endpoints: list[str]


def attach_portal(app: FastAPI, ledger: SQLiteLedger, supply: Supply | None = None) -> None:
    Portal = Annotated[Principal, Depends(permitted(ledger, "portal"))]  # noqa: N806 - it names a type
    # Not the staff's own, so that customers can't keep them waiting.
    adding = anyio.CapacityLimiter(1)

    @app.post("/portal/users/find")
    def find_customer(_: Portal, body: Address) -> Customer:
        """By exact address, which is in the body so that no log of addresses visited keeps it."""
        return Customer(**ledger.customer(email=body.email))

    @app.get("/portal/users/{user_id}")
    def read_customer(_: Portal, user_id: Id) -> Customer:
        return Customer(**ledger.customer(user_id))

    @app.get("/portal/users/{user_id}/balance")
    def customer_balance(_: Portal, user_id: Id) -> Balance:
        ledger.customer(user_id)
        return Balance.model_validate(ledger.balance(user_id))

    @app.get("/portal/users/{user_id}/credits")
    def customer_credits(_: Portal, user_id: Id) -> Listed[CustomerCredit]:
        ledger.customer(user_id)
        return Listed(data=[CustomerCredit(**row) for row in ledger.credits(user_id)])

    @app.get("/portal/users/{user_id}/totals")
    async def customer_totals(
        _: Portal,
        user_id: Id,
        start_time: Start,
        end_time: End = None,
        by: Literal["day", "model"] = "model",
        limit: Most = 100,
    ) -> CustomerTotals:
        """What they used and were charged between two times, for any number of requests."""
        end = time.time() + 1 if end_time is None else end_time

        def add() -> CustomerTotals:
            ledger.customer(user_id)
            found = totals(ledger, start_time, end, by, limit, user_id)
            return CustomerTotals.model_validate(found.model_dump())

        return await anyio.to_thread.run_sync(add, limiter=adding)

    @app.get("/portal/users/{user_id}/keys")
    def customer_keys(_: Portal, user_id: Id) -> Listed[CustomerKey]:
        ledger.customer(user_id)
        found = [row for row in ledger.keys(user_id) if is_customer_key(row)]
        return Listed(
            data=[CustomerKey(**{**row, "scopes": json.loads(row["scopes"])}) for row in found]
        )

    @app.post("/portal/users/{user_id}/keys", status_code=201)
    def create_customer_key(who: Portal, user_id: Id, body: NewCustomerKey) -> IssuedKey:
        ledger.customer(user_id)
        detail = {"user_id": user_id, "scopes": sorted(set(body.scopes))}
        with ledger.recorded(who.key_id, "key.create", None, detail):
            key_id, secret = ledger.create_key(
                user_id, body.name, frozenset(body.scopes), body.expires, at_most=MOST_KEYS
            )
        return IssuedKey(key_id=key_id, secret=secret)

    @app.post("/portal/users/{user_id}/keys/{key_id}/rotate", status_code=201)
    def rotate_customer_key(who: Portal, user_id: Id, key_id: Id) -> IssuedKey:
        ledger.customer(user_id)
        with ledger.recorded(who.key_id, "key.rotate", key_id, {"user_id": user_id}):
            new_id, secret = ledger.rotate_key(key_id, customer=user_id)
        return IssuedKey(key_id=new_id, secret=secret)

    @app.post("/portal/users/{user_id}/keys/{key_id}/revoke")
    def revoke_customer_key(who: Portal, user_id: Id, key_id: Id) -> Done:
        ledger.customer(user_id)
        with ledger.recorded(who.key_id, "key.revoke", key_id, {"user_id": user_id}):
            ledger.revoke_key(key_id, customer=user_id)
        return Done()

    @app.get("/portal/prices")
    def prices_for_sale(_: Portal) -> Listed[PriceForSale]:
        return Listed(data=[_for_sale(row) for row in ledger.prices() if row["active"]])

    @app.get("/portal/models")
    async def served_models(_: Portal) -> Listed[ServedModel]:
        """What each model for sale can be used for, to offer a customer only what can work."""
        if supply is None:
            raise SupplyUnavailable(NO_SUPPLY)
        served: dict[str, set[str]] = defaultdict(set)
        for found in supply.found().models:
            served[found.model].update(*(runner.endpoints for runner in found.runners))

        def of(price: dict[str, Any]) -> ServedModel:
            fits = {e for e in served[price["model"]] if charged_by(e) == price["unit"]}
            return ServedModel(model=price["model"], endpoints=sorted(fits))

        return Listed(data=[of(row) for row in ledger.prices() if row["active"]])

    attach_reports(app, ledger, CUSTOMER_REPORTS)


def _for_sale(row: dict[str, Any]) -> PriceForSale:
    rates: dict[str, str | None] = {
        name: row[name] for name in ("per_minute", "per_million_characters", "per_image")
    }
    if row["unit"] == "token":
        rates |= {
            "input_per_million": row["input_rate"],
            "cached_input_per_million": row["cached_rate"],
            "output_per_million": row["output_rate"],
        }
    # A rate can be stored as it was typed, such as 1E+1.
    plain = {k: None if v is None else format(Decimal(v), "f") for k, v in rates.items()}
    return PriceForSale(model=row["model"], currency=row["currency"], unit=row["unit"], **plain)
