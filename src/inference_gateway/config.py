"""Configuration values. Only the application composition root loads the environment."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from inference_gateway.adapters.alterations import DEFAULTS, Alterations
from inference_gateway.core.accounting import Price
from inference_gateway.core.realtime import Dialect


@dataclass(frozen=True)
class Settings:
    api_key: str | None = field(default=None, repr=False)
    timeout_seconds: float = 300
    backend: Literal["fake", "livepeer"] = "fake"
    accounting_db: str | None = None
    alterations: Alterations = DEFAULTS
    # The operator's API, on a port of its own. None leaves it closed; 0 takes any free port.
    admin_port: int | None = None
    admin_host: str = "127.0.0.1"
    # Realtime sessions open at once: for one user of the registry, and for the whole gateway.
    realtime_sessions_per_user: int = 1
    realtime_max_sessions: int = 16
    # What GATEWAY_CATALOG_FILE says, when it is set.
    catalog_routes: tuple["ModelRoute", ...] = ()
    catalog_prices: tuple[Price, ...] = ()

    def __post_init__(self) -> None:
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive and finite")
        if self.accounting_db and self.api_key:
            raise ValueError("Registry mode cannot also use a legacy shared key")
        if self.admin_port is not None:
            if not self.accounting_db:
                raise ValueError("The admin port needs GATEWAY_ACCOUNTING_DB")
            if not 0 <= self.admin_port <= 65535:
                raise ValueError("The admin port must be between 0 and 65535")
        if self.api_key == "":
            raise ValueError("api_key cannot be empty")
        if min(self.realtime_sessions_per_user, self.realtime_max_sessions) < 1:
            raise ValueError("Realtime session limits must be at least 1")
        if self.backend not in {"fake", "livepeer"}:
            raise ValueError("backend must be fake or livepeer")


# Route settings that shape a translated request.
TRANSLATION_ONLY = frozenset(
    {"upstream_api", "disable_thinking", "capabilities", "reasoning_efforts", "input_media"}
)


def _runner_path(value: str) -> str:
    if not value.startswith("/") or "?" in value or "#" in value:
        raise ValueError("a runner's path starts with / and carries no query")
    return value


RunnerPath = Annotated[str, AfterValidator(_runner_path)]


class RealtimeConnect(BaseModel):
    """How a runner's socket is opened. Configured, because discovery doesn't say it reliably."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    # `direct` opens the socket. `client_secret` first asks for a secret that works once; where it
    # asks is also what sets a call's dialect.
    style: Literal["direct", "client_secret"] = "direct"
    path: RunnerPath = "/v1/realtime"
    dialects: tuple[Dialect, ...] = ("current",)
    secret_paths: Mapping[Dialect, RunnerPath] = Field(default_factory=dict)

    @model_validator(mode="after")
    def coherent(self) -> "RealtimeConnect":
        if self.style == "client_secret":
            if not self.secret_paths or "dialects" in self.model_fields_set:
                raise ValueError("client_secret needs secret_paths, which name the dialects")
        elif self.secret_paths or not self.dialects:
            raise ValueError("direct takes dialects, at least one, and no secret_paths")
        return self

    @property
    def serves(self) -> frozenset[Dialect]:
        return frozenset(self.secret_paths if self.style == "client_secret" else self.dialects)


# Builder Core's own limit on a session sits this far behind the gateway's, for a gateway that lost
# track of one. Core allows a day unless told otherwise.
GRACE_SECONDS = 30


class RealtimeOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    connect: RealtimeConnect = RealtimeConnect()
    max_session_seconds: int = Field(default=3600, gt=0, le=86400 - GRACE_SECONDS)
    keepalive_path: RunnerPath | None = None
    # An MCP tool gives the runner an address and often the customer's credential for it.
    allow_mcp: bool = False


class ModelRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str = Field(min_length=1)
    app: str = Field(min_length=1)
    upstream_model: str | None = Field(default=None, min_length=1)
    # `native` forwards the client's message; `validated` translates it for a chat-only runner;
    # `realtime` holds a live session.
    mode: Literal["validated", "native", "realtime"] = "native"
    realtime: RealtimeOptions | None = None
    upstream_api: Literal["chat_completions", "responses"] = "chat_completions"
    # The initial Qwen runner supports this vLLM extension. Other routes can omit it.
    disable_thinking: bool = True
    capabilities: frozenset[
        Literal[
            "structured_output",
            "reasoning",
            "stop",
            "parallel_tools",
            "sampling",
            "reasoning_budget",
            "media_input",
        ]
    ] = frozenset()

    reasoning_efforts: frozenset[Literal["minimal", "low", "medium", "high", "xhigh", "max"]] = (
        frozenset()
    )
    input_media: frozenset[Literal["image", "audio"]] = frozenset()
    # Shown in model lists. Runners self-report metadata, so these stay operator-owned.
    display_name: str | None = Field(default=None, min_length=1)
    description: str | None = Field(default=None, min_length=1)
    release_date: date | None = None

    @model_validator(mode="after")
    def coherent_capabilities(self) -> "ModelRoute":
        if self.realtime is not None and self.mode != "realtime":
            raise ValueError("realtime settings need a route with mode realtime")
        if self.mode != "validated" and (given := TRANSLATION_ONLY & self.model_fields_set):
            # They would do nothing: the runner reads the client's own message.
            raise ValueError(f"{', '.join(sorted(given))} need a route with mode validated")
        if self.upstream_model is not None and self.upstream_model != self.name:
            raise ValueError("Model name must match metadata and upstream identity")
        if (self.reasoning_efforts or "reasoning_budget" in self.capabilities) and (
            "reasoning" not in self.capabilities
        ):
            raise ValueError("Reasoning controls require the reasoning capability")
        if bool(self.input_media) != ("media_input" in self.capabilities):
            raise ValueError("Media input requires explicit supported media kinds")
        return self


class LivepeerSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    # The engine tenant the gateway's actor belongs to: the id of the grant that pays for it.
    tenant_id: str = Field(default="default", min_length=1)
    # The one engine actor every job runs as; gateway users are attributed in the gateway's ledger.
    actor_id: str = Field(default="shared-application", min_length=1)
    # What the live composition root allots to that actor from the grant when it has no allocation.
    allotment_usd: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    # Warn once no more than this is left of the allowance. None is a fifth of the allotment.
    allowance_warning_usd: Decimal | None = Field(
        default=None, ge=0, max_digits=18, decimal_places=6
    )
    routes: tuple[ModelRoute, ...] = (
        ModelRoute(name="qwen3.8-27b", app="blueclaw/chat/qwen3.8-27b"),
    )
    approved_orchestrators: tuple[str, ...] = ()
    timeout_seconds: float = Field(default=300, gt=0, le=3600)
    first_byte_timeout_seconds: float = Field(default=60, gt=0, le=3600)
    idle_timeout_seconds: float = Field(default=60, gt=0, le=3600)
    max_attempts: int = Field(default=3, ge=1, le=10)
    max_event_bytes: int = Field(default=1048576, gt=0)
    max_output_bytes: int = Field(default=8388608, gt=0)
    realtime_max_sessions: int = Field(default=16, ge=1)
    # Ask chat runners for running totals, so a client that leaves early is charged.
    running_usage: bool = True

    @property
    def warn_below(self) -> Decimal:
        if self.allowance_warning_usd is not None:
            return self.allowance_warning_usd
        return (self.allotment_usd or Decimal(0)) / 5

    @model_validator(mode="after")
    def unique_routes(self) -> "LivepeerSettings":
        for name in {r.name for r in self.routes}:
            if len({r.mode for r in self.routes if r.name == name}) != 1:
                raise ValueError("A model must have one route mode")
        if not self.routes or len({(r.name, r.app) for r in self.routes}) != len(self.routes):
            raise ValueError("Configure at least one route with unique model/app pairs")
        return self
