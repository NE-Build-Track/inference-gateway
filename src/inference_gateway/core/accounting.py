"""Identity, retail pricing, and the backend-neutral wholesale observation port."""

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any, Literal, Protocol

from inference_gateway.core.models import Characters, Finished, Images, Seconds, Usage

SCOPES = frozenset({"inference", "reports", "admin", "portal"})
# What a customer's own key may do, and so what a customer may manage for themselves.
CUSTOMER_SCOPES = frozenset({"inference", "reports"})
QUANTUM = Decimal("0.000000001")

# Observations that further refreshes cannot improve, apart from a late correction.
SETTLED_STATUSES = frozenset({"none", "observed", "corrected", "unavailable"})
# More tokens than any one request can use. A runner that reports more has miscounted.
MAX_REQUEST_TOKENS = 10_000_000
MAX_RECORDING_SECONDS = 86_400  # Likewise: no upload the gateway takes is a day long.
# How a realtime session is recorded. Its seconds are time open, and any other request's are audio.
REALTIME = "realtime"
# What a running request sets aside from a prepaid balance, unless its price says otherwise.
DEFAULT_HOLD = Decimal("0.05")
REFRESH_FLOOR = 60.0
SETTLED_FOR = 86400.0
UNRESOLVED_FOR = 7 * 86400.0
PAUSED = 253402300799.0  # Waits for an operator's explicit redrive.


# As OpenAI answers an organization whose prepaid credit has run out.
BALANCE_CODE = "credit_balance_exhausted"
BALANCE_MESSAGE = "Your prepaid balance is too low for this request. Add credit to continue."


class Missing(ValueError):
    """No such user, key, price or request."""


class Conflict(ValueError):
    """The ID was already used for something else."""


NOT_FOR_SALE = "Model has no configured retail price"


class NoPrice(ValueError):
    """The model is not for sale: it has no active price of the kind the endpoint charges by."""


class BalanceTooLow(Exception):
    """A prepaid balance can't pay for the request, and nothing ran. Clients see the message."""

    def __init__(self, message: str = BALANCE_MESSAGE) -> None:
        super().__init__(message)


class LedgerUnavailable(Exception):
    """The database can't be written now, so no new request may start. It can pass."""


NOT_RECORDING = "The gateway can't record new requests right now. Try again shortly."


def plain(amount: Decimal) -> str:
    """An amount as digits: `str` writes zero as `0E-9` and small charges as `3.00E-7`."""
    return format(amount, "f")


def believable(usage: Usage) -> bool:
    """Whether a runner's counts could be real. A count that can't be is never charged or kept."""
    if isinstance(usage, Characters | Images):
        return True  # The gateway counted them itself.
    if isinstance(usage, Seconds):
        return usage.count <= MAX_RECORDING_SECONDS
    return max(usage.input_tokens, usage.output_tokens) <= MAX_REQUEST_TOKENS


def next_refresh(now: float, created: float, settled: bool) -> float:
    """Refresh a request often while it is young, when corrections are likeliest, then stop.

    The interval is a tenth of the request's age, and never under a minute. A settled request is
    checked for corrections for a day, and an unresolved one for a week.
    """
    age = max(0.0, now - created)
    if age >= (SETTLED_FOR if settled else UNRESOLVED_FOR):
        return PAUSED
    return now + max(REFRESH_FLOOR, age / 10)


EMAIL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")


def email_address(text: str) -> str:
    """The one form in which an address is kept and compared.

    ASCII only, and checked before the case is changed: some other letters turn into ASCII ones, so
    two people's addresses could become the same.
    """
    address = text.strip()
    if address.isascii() and len(address) <= 254 and EMAIL.fullmatch(address.lower()):
        return address.lower()
    raise ValueError("Give one email address, such as ann@example.com")


@dataclass(frozen=True)
class Principal:
    user_id: str
    key_id: str
    scopes: frozenset[str]

    def permits(self, scope: str) -> bool:
        return scope in self.scopes or "admin" in self.scopes


Unit = Literal["token", "minute", "character", "image"]
Billing = Literal["prepaid", "unlimited"]

# How many seconds a session holds money for, beyond its time so far.
SESSION_AHEAD = 60


@dataclass(frozen=True)
class Price:
    """A model's retail rate: by tokens, by the characters spoken, by the image, or by the minute,
    which is of a session's open time or of a recording."""

    version: str
    model: str
    currency: str
    input_per_million: Decimal
    output_per_million: Decimal
    cached_input_per_million: Decimal | None = None
    per_minute: Decimal | None = None
    hold: Decimal = DEFAULT_HOLD
    per_million_characters: Decimal | None = None
    per_image: Decimal | None = None

    @classmethod
    def by_minute(
        cls, version: str, model: str, currency: str, rate: Decimal, hold: Decimal = DEFAULT_HOLD
    ) -> "Price":
        return cls(version, model, currency, Decimal(0), Decimal(0), None, rate, hold)

    @classmethod
    def by_character(cls, version: str, model: str, currency: str, rate: Decimal) -> "Price":
        zero = Decimal(0)
        return cls(version, model, currency, zero, zero, per_million_characters=rate)

    @classmethod
    def by_image(cls, version: str, model: str, currency: str, rate: Decimal) -> "Price":
        return cls(version, model, currency, Decimal(0), Decimal(0), per_image=rate)

    @property
    def free(self) -> bool:
        rates = (
            self.input_per_million,
            self.output_per_million,
            self.cached_input_per_million,
            self.per_minute,
            self.per_million_characters,
            self.per_image,
        )
        return not any(rates)

    def set_aside(self, seconds: int = 0, count: int = 0, *, recording: bool = False) -> Decimal:
        """What a running request holds: a session's time so far and one more minute, the whole
        charge for speech and images, which is known before they start, or `hold`. A recording's
        length isn't known."""
        if self.free:
            return Decimal(0)
        if self.unit == "character":
            return self.charge_characters(count)
        if self.unit == "image":
            return self.charge_images(count)
        if self.per_minute is None or recording:
            return self.hold
        return self.charge_time(seconds + SESSION_AHEAD)

    @property
    def unit(self) -> Unit:
        if self.per_million_characters is not None:
            return "character"
        if self.per_image is not None:
            return "image"
        return "token" if self.per_minute is None else "minute"

    def charge_characters(self, characters: int) -> Decimal:
        if self.per_million_characters is None or characters < 0:
            raise ValueError("Speech needs a character price and a count")
        with localcontext() as context:
            context.prec = 50
            return (Decimal(characters) * self.per_million_characters / 1000000).quantize(
                QUANTUM, rounding=ROUND_HALF_EVEN
            )

    def charge_images(self, images: int) -> Decimal:
        if self.per_image is None or images < 0:
            raise ValueError("Images need an image price and a count")
        with localcontext() as context:
            context.prec = 50
            return (images * self.per_image).quantize(QUANTUM, rounding=ROUND_HALF_EVEN)

    def charge_time(self, seconds: int) -> Decimal:
        if self.per_minute is None or seconds < 0:
            raise ValueError("Time needs a minute price and a duration")
        with localcontext() as context:
            context.prec = 50
            return (Decimal(seconds) * self.per_minute / 60).quantize(
                QUANTUM, rounding=ROUND_HALF_EVEN
            )

    def __post_init__(self) -> None:
        if (
            not self.version
            or not self.model
            or len(self.currency) != 3
            or not self.currency.isascii()
            or not self.currency.isalpha()
        ):
            raise ValueError("Price requires version, model and three-letter currency")
        for rate in (
            self.input_per_million,
            self.output_per_million,
            self.cached_input_per_million or self.input_per_million,
            self.per_minute or Decimal(0),
            self.per_million_characters or Decimal(0),
            self.per_image or Decimal(0),
            self.hold,
        ):
            if not rate.is_finite() or rate < 0 or rate > Decimal("1000000000"):
                raise ValueError("Invalid retail rate")

    def charge(self, usage: Finished) -> Decimal:
        if self.unit != "token":
            raise ValueError(f"A {self.unit} price doesn't charge tokens")
        if (
            usage.input_tokens < 0
            or usage.output_tokens < 0
            or not 0 <= usage.cached_input_tokens <= usage.input_tokens
        ):
            raise ValueError("Negative usage")
        if not believable(usage):
            raise ValueError("Impossible token count")
        with localcontext() as context:
            context.prec = 50
            return (
                (
                    Decimal(usage.input_tokens - usage.cached_input_tokens) * self.input_per_million
                    + Decimal(usage.cached_input_tokens)
                    * (
                        self.cached_input_per_million
                        if self.cached_input_per_million is not None
                        else self.input_per_million
                    )
                    + Decimal(usage.output_tokens) * self.output_per_million
                )
                / Decimal(1000000)
            ).quantize(QUANTUM, rounding=ROUND_HALF_EVEN)


@dataclass(frozen=True)
class Observation:
    """A dated derived view, never a claim of final payment settlement."""

    status: str
    job_id: str | None = None
    amount: str | None = None
    currency: str | None = None
    usage: Finished | None = None
    attempts: tuple[dict[str, Any], ...] = ()
    basis: str = "backend_reported"
    usage_reported: bool = False
    quantities: dict[str, int] = field(default_factory=dict)
    usage_source: str | None = None

    def __post_init__(self) -> None:
        if self.status not in {
            "none",
            "pending",
            "observed",
            "corrected",
            "unknown",
            "unavailable",
        }:
            raise ValueError("Invalid accounting observation status")
        if self.amount is not None:
            amount = Decimal(self.amount)
            if not amount.is_finite() or amount < 0 or not self.currency:
                raise ValueError("Invalid wholesale amount")
        if any(v < 0 for v in self.quantities.values()):
            raise ValueError("Invalid wholesale usage")


class AccountingSource(Protocol):
    async def observe(
        self, request_id: str, job_id: str | None, usage: Usage | None, created: float
    ) -> Observation:
        """Read/reconcile accounting only; never run inference or invent a zero cost.

        `created` is when the gateway admitted the request, so a job search can stay near it.
        """
        ...


class Ledger(Protocol):
    def record_usage(self, request_id: str, usage: Finished) -> None: ...
    def outcome(self, request_id: str, status: str) -> None: ...
