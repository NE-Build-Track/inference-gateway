"""What the APIs on the private port answer, described so that a client can be generated from it.

Money is a decimal string, never a number, so that no reader rounds it. Times are Unix seconds.
"""

from typing import Any, Literal, get_args

from pydantic import BaseModel, Field

from inference_gateway.core.accounting import Billing, Unit

Outcome = Literal["running", "succeeded", "failed", "disconnected", "interrupted"]
OUTCOMES: tuple[str, ...] = get_args(Outcome)
BillingStatus = Literal["pending", "charged", "not_billable"]
Scope = Literal["inference", "reports", "admin", "portal"]


class Mistake(BaseModel):
    type: str
    message: str


class Refused(BaseModel):
    """Any answer that isn't a success. The message never repeats a value that was sent."""

    error: Mistake


class Listed[T](BaseModel):
    data: list[T]


class Done(BaseModel):
    ok: Literal[True] = True


class IssuedKey(BaseModel):
    """The only time the secret is shown."""

    key_id: str
    secret: str


# --- Users, keys, prices and the change log ---


class Balance(BaseModel):
    """`available` is the balance less what running requests hold."""

    billing: Billing
    currency: str
    balance: str
    held: str
    available: str


class User(Balance):
    id: str
    name: str
    email: str | None
    disabled: bool


class UserPage(Listed[User]):
    has_more: bool


class CreditRecord(BaseModel):
    """Money added, or taken back if negative."""

    id: str
    user_id: str
    amount: str
    currency: str
    reason: str
    created: float


class KeyRecord(BaseModel):
    id: str
    user_id: str
    name: str
    scopes: list[Scope]
    created: float
    expires: float | None
    revoked: bool


class PriceRecord(BaseModel):
    """One version of a model's price. Token rates are "0" when the unit is another."""

    version: str
    model: str
    currency: str
    unit: Unit
    active: bool
    input_rate: str
    cached_rate: str | None
    output_rate: str
    per_minute: str | None
    per_million_characters: str | None
    per_image: str | None
    hold: str


class PriceSet(BaseModel):
    """The price now for sale, under the names it was sent with."""

    version: str
    model: str
    currency: str
    unit: Unit
    active: Literal[True] = True
    input_per_million: str
    cached_input_per_million: str | None
    output_per_million: str
    per_minute: str | None
    per_million_characters: str | None
    per_image: str | None
    hold: str


class ChangeRecord(BaseModel):
    """`actor` is a key's ID, or `cli`. `staff` is whom that key's owner said was using it."""

    id: int
    created: float
    actor: str
    staff: str | None
    action: str
    target: str | None
    detail: dict[str, Any]


# --- Requests ---


class CustomerRequest(BaseModel):
    """All that a customer is shown of a request. `retail_amount` is null until it is known."""

    id: str
    key_id: str
    model: str
    protocol: str
    created: float
    outcome: Outcome
    billing_status: BillingStatus
    input_tokens: int | None
    cached_input_tokens: int | None
    output_tokens: int | None
    seconds: int | None
    characters: int | None
    images: int | None
    currency: str
    retail_amount: str | None


class Entry(BaseModel):
    id: str
    request_id: str
    kind: Literal["charge", "adjustment"]
    amount: str
    currency: str
    reason: str
    created: float


class RequestRecord(CustomerRequest):
    """`wholesale` is what the network charged the gateway."""

    user_id: str
    backend: str
    updated: float
    price_version: str
    prepaid: int = Field(description="1 if the user's balance pays, or 0")
    hold: str | None
    entries: list[Entry]
    job_id: str | None
    wholesale_status: str
    wholesale_amount: str | None
    wholesale_currency: str | None
    wholesale_basis: str | None
    wholesale_usage: dict[str, int]
    wholesale_usage_source: str | None
    attempts: list[dict[str, Any]] = Field(description="Builder Core's own records")
    reconciled: float | None
    next_reconcile: float
    reconcile_failures: int
    report_pending: int = Field(description="1 while the engine lacks the usage, or 0")


# --- Reports ---


class Page[T](BaseModel):
    """Send `next_page` as `page`, with the same query, while `has_more`."""

    object: Literal["page"]
    data: list[T]
    has_more: bool
    next_page: str | None


class Amount(BaseModel):
    amount: str
    currency: str


class CustomerTotal(BaseModel):
    """Amounts have one entry for each currency. An `unknown` counts the requests they leave out.

    `failed` includes the requests that a stopping gateway interrupted.
    """

    requests: int
    failed: int
    input_tokens: int
    output_tokens: int
    seconds: int
    characters: int
    images: int
    charges: list[Amount]
    charge_unknown: int


class Total(CustomerTotal):
    """What staff see besides: the network cost, and what is left of the charges."""

    costs: list[Amount]
    cost_unknown: int
    margins: list[Amount]
    margin_unknown: int


class TotalRow(Total):
    """One part of a total. It has the field that it was asked for by, and the others are null."""

    start_time: int | None
    model: str | None
    user_id: str | None


class Totals(BaseModel):
    total: Total
    data: list[TotalRow]
    has_more: bool


class CustomerTotalRow(CustomerTotal):
    """One day or one model. The other of the two is null."""

    start_time: int | None
    model: str | None


class CustomerTotals(BaseModel):
    total: CustomerTotal
    data: list[CustomerTotalRow]
    has_more: bool


class Bucket[T](BaseModel):
    object: Literal["bucket"]
    start_time: int
    end_time: int
    results: list[T]
    gateway_unresolved_requests: int


class Grouped(BaseModel):
    """Each of these is there only if the report is grouped by it."""

    api_key_id: str | None = None
    user_id: str | None = None
    project_id: str | None = None
    workspace_id: str | None = None
    model: str | None = None
    description: str | None = None
    line_item: str | None = None
    outcome: Outcome | None = None


class UsageResult(Grouped):
    object: Literal["organization.usage.completions.result"]
    num_model_requests: int
    input_tokens: int
    input_cached_tokens: int
    output_tokens: int
    session_seconds: int
    audio_seconds: int
    characters: int
    images: int
    gateway_unresolved_requests: int


class CostResult(Grouped):
    """`amount` is null if no charge in the group is known yet."""

    amount: str | None
    currency: str
    gateway_unresolved_requests: int


class NetworkObservation(BaseModel):
    request_id: str
    status: str
    basis: str | None
    observed_at: float | None
    amount: str | None
    attempts: list[dict[str, Any]]


class NetworkCostResult(Grouped):
    """`known_margin` covers only the requests whose charge and cost are known in one currency."""

    amount: str | None
    currency: str | None
    exact_amount: str | None
    known_margin: str | None
    margin_unresolved_requests: int
    observations: list[NetworkObservation]
    gateway_unresolved_requests: int


# --- The network's side ---


class AllowanceRecord(BaseModel):
    """What the gateway may spend on the network. An amount is null when the provider doesn't say.

    `low` is true once `available` is no more than `warn_below`, or `status` isn't `active`.
    """

    status: str
    currency: str
    granted: str | None
    spent: str | None
    available: str | None
    warn_below: str
    low: bool


class RunnerRecord(BaseModel):
    """`endpoints` is empty for a runner that doesn't offer the model, which gets no requests."""

    orchestrator: str
    endpoints: list[str]
    capacity: int | None
    free: int | None
    price_usd: str | None
    unit: str | None


class ModelSupplyRecord(BaseModel):
    model: str
    app: str
    mode: Literal["validated", "native", "realtime"]
    runners: list[RunnerRecord]


class SupplyRecord(Listed[ModelSupplyRecord]):
    """Every model the gateway routes, with the runners found for it. While `fresh` is false, the
    list is too old to use, and requests are refused."""

    fresh: bool
    observed: float | None


# --- Reports in the shape of Anthropic's ---


class AnthropicBucket[T](BaseModel):
    starting_at: str
    ending_at: str
    results: list[T]
    gateway_unresolved_requests: int


class AnthropicPage[T](BaseModel):
    data: list[AnthropicBucket[T]]
    has_more: bool
    next_page: str | None


class CacheCreation(BaseModel):
    ephemeral_5m_input_tokens: int
    ephemeral_1h_input_tokens: int


class MessagesUsageResult(BaseModel):
    api_key_id: str | None = None
    workspace_id: str | None = None
    model: str | None = None
    uncached_input_tokens: int
    cache_read_input_tokens: int
    cache_creation: CacheCreation
    output_tokens: int
    gateway_unresolved_requests: int


class MessagesCostResult(BaseModel):
    """`amount` is in cents, as Anthropic gives it."""

    workspace_id: str | None = None
    description: str | None = None
    amount: str
    currency: Literal["USD"]
    gateway_unresolved_requests: int
