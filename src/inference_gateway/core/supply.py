"""What the gateway may still spend on the network, and the runners it can spend it on."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class SupplyUnavailable(Exception):
    """The network's side can't be read or reached now, and nothing was asked of it. It can pass."""


class Unconfirmed(Exception):
    """An addition was sent, and nobody can say yet whether it counts. Repeating it is safe."""


@dataclass(frozen=True)
class Allowance:
    """An amount is None when the payment provider doesn't say. Spending is reported late, so a
    little more than `available` may already be gone."""

    status: str
    currency: str
    granted: Decimal | None
    spent: Decimal | None
    available: Decimal | None
    warn_below: Decimal

    @property
    def low(self) -> bool:
        """Whether requests are failing for it, or may soon."""
        return self.status != "active" or (
            self.available is not None and self.available <= self.warn_below
        )


@dataclass(frozen=True)
class FoundRunner:
    orchestrator: str
    # Empty when it runs the app without offering this model, so no request goes to it.
    endpoints: tuple[str, ...]
    capacity: int | None
    free: int | None
    price_usd: Decimal | None
    unit: str | None


@dataclass(frozen=True)
class ModelSupply:
    model: str
    app: str
    mode: str
    runners: tuple[FoundRunner, ...]


@dataclass(frozen=True)
class Found:
    """`fresh` is false once the list is too old to send requests by."""

    fresh: bool
    observed: float | None
    models: tuple[ModelSupply, ...]


class Supply(Protocol):
    async def allowance(self) -> Allowance: ...

    async def add(self, amount: Decimal, operation_id: str) -> None:
        """Adds to the allowance once per operation ID. Refusals are ValueErrors with fixed text."""
        ...

    def found(self) -> Found: ...
