"""The gateway's allowance and runners, read and changed through the embedded Builder Core."""

import asyncio
from decimal import ROUND_FLOOR, Decimal
from urllib.parse import urlsplit

from livepeer_builder import ActorContext, EngineError, Money, OperationConflict, Runner
from livepeer_builder.api import EngineApi
from livepeer_builder.contracts.payments import TopUpRequest
from livepeer_builder.errors import (
    AccessDenied,
    InvalidRequest,
    NotFound,
    ProviderError,
    ProviderOutcomeUnknown,
    ProviderUnavailable,
)

from inference_gateway.backends.discovery import declared_endpoints, from_approved, model_name
from inference_gateway.backends.native_selection import native_endpoints
from inference_gateway.config import LivepeerSettings, ModelRoute
from inference_gateway.core.accounting import QUANTUM, Conflict
from inference_gateway.core.supply import (
    Allowance,
    Found,
    FoundRunner,
    ModelSupply,
    SupplyUnavailable,
    Unconfirmed,
)

READ_SECONDS = 10
UNREADABLE = "The payment provider can't be read right now"
# Builder Core resumes an unfinished command only after two minutes (LPB_OPERATION_STALE_S).
AGAIN = "Wait two minutes and send it again unchanged: the amount is added once"
UNREACHABLE = f"The payment provider can't be reached, so nothing was added. {AGAIN}"
REFUSED = "The payment provider refused. Check that the grant still has this much to give"
UNCONFIRMED = f"The payment provider hasn't confirmed this yet. {AGAIN}"


def serves(
    route: ModelRoute, runner: Runner, approved: frozenset[tuple[str, str, int]]
) -> frozenset[str]:
    """What a runner of the route's app offers for the route's model, whether it is busy or not."""
    if not from_approved(runner, approved):
        return frozenset()
    if route.mode == "realtime":
        return frozenset({"realtime"}) if runner.mode == "persistent" else frozenset()
    if route.mode == "native":
        return native_endpoints(runner, route.name)
    if model_name(runner) != route.name:
        return frozenset()
    declared = declared_endpoints(runner)
    # A decision runner refuses chat even if its route forgot `mode: native`.
    return frozenset({route.upstream_api} if declared is None else {route.upstream_api} & declared)


def _amount(money: Money | None) -> Decimal | None:
    """To the ledger's nine places, and never more than there is."""
    return None if money is None else money.amount.quantize(QUANTUM, rounding=ROUND_FLOOR)


def _refused(error: EngineError) -> bool:
    """Builder Core's own rule for an answer that says the command did nothing."""
    if isinstance(error, ProviderError):
        return 400 <= error.status_code < 500 and error.status_code != 408
    return isinstance(error, InvalidRequest | NotFound | AccessDenied)


class LivepeerSupply:
    def __init__(
        self,
        engine: EngineApi,
        settings: LivepeerSettings,
        approved: frozenset[tuple[str, str, int]],
        operator_id: str,
    ) -> None:
        self._engine, self._settings, self._approved = engine, settings, approved
        self._reader = ActorContext(
            actor_id=settings.actor_id,
            tenant_id=settings.tenant_id,
            permissions=frozenset({"costs.read"}),
        )
        self._operator = ActorContext(
            actor_id=operator_id,
            tenant_id=settings.tenant_id,
            credential_kind="tenant_admin",
            permissions=frozenset({"admin.allocations"}),
        )

    async def allowance(self) -> Allowance:
        try:
            async with asyncio.timeout(READ_SECONDS):
                read = await self._engine.payments.allowance(self._reader)
        except (EngineError, TimeoutError):
            raise SupplyUnavailable(UNREADABLE) from None
        amounts = (read.granted, read.spent, read.available)
        granted, spent, available = map(_amount, amounts)
        return Allowance(
            status=read.status,
            currency=next((m.currency for m in amounts if m is not None), "USD").lower(),
            granted=granted,
            spent=spent,
            available=available,
            warn_below=self._settings.warn_below,
        )

    async def add(self, amount: Decimal, operation_id: str) -> None:
        """Builder Core keeps the reference until it knows the outcome, so a repeat is safe."""
        # `5` and `5.0` are one amount to a person, but two requests to the provider.
        written = Decimal(format(amount.normalize(), "f"))
        request = TopUpRequest(
            amount=Money(amount=written, currency="USD"),
            operation_ref=f"gateway-add-{operation_id}",
        )
        tenant, actor = self._settings.tenant_id, self._settings.actor_id
        try:
            await self._engine.payments.top_up(self._operator, tenant, actor, request)
        except OperationConflict:
            raise Conflict("This operation ID was used for another amount") from None
        except EngineError as error:
            if _refused(error):
                raise ValueError(REFUSED) from None
            if isinstance(error, ProviderUnavailable) and not isinstance(
                error, ProviderOutcomeUnknown
            ):
                raise SupplyUnavailable(UNREACHABLE) from None
            raise Unconfirmed(UNCONFIRMED) from None

    def _runner(self, route: ModelRoute, runner: Runner) -> FoundRunner:
        place = urlsplit(runner.orchestrator_url or runner.url)
        price = runner.price_info
        return FoundRunner(
            orchestrator=f"{place.scheme}://{place.netloc.rpartition('@')[2]}",
            endpoints=tuple(sorted(serves(route, runner, self._approved))),
            capacity=runner.capacity,
            free=runner.capacity_available,
            price_usd=price.price_usd if price else None,
            unit=price.unit if price else None,
        )

    def found(self) -> Found:
        health = self._engine.health()
        observed = health.discovery_observed_at
        return Found(
            fresh=health.discovery_fresh,
            observed=observed.timestamp() if observed else None,
            models=tuple(
                ModelSupply(
                    route.name,
                    route.app,
                    route.mode,
                    tuple(
                        self._runner(route, runner)
                        for runner in self._engine.discovery.candidates(route.app)
                    ),
                )
                for route in self._settings.routes
            ),
        )
