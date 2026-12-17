"""Constrain the engine's discovered supply to configured apps and approved origins."""

import json
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from livepeer_builder import JobRequest, NoCapacity, Runner
from livepeer_builder.protocols import DiscoverySource, SelectionPolicy

from inference_gateway.adapters.runner_metadata import PROFILES

NATIVE = "native.http.v1"


def origin(url: str) -> tuple[str, str, int]:
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("Orchestrator allowlist entries must be HTTP(S) origins")
    return (
        parsed.scheme,
        parsed.hostname.lower(),
        parsed.port or (443 if parsed.scheme == "https" else 80),
    )


class FilteredDiscovery:
    """Keeps runners of the routes' apps from approved origins, with their records unchanged."""

    def __init__(
        self,
        inner: DiscoverySource,
        apps: frozenset[str],
        approved: tuple[str, ...],
    ) -> None:
        self._inner = inner
        self._apps = apps
        self._origins = frozenset(origin(url) for url in approved)

    async def fetch(self) -> tuple[Runner, ...]:
        return tuple(
            runner
            for runner in await self._inner.fetch()
            if runner.app in self._apps and from_approved(runner, self._origins)
        )


def from_approved(runner: Runner, origins: frozenset[tuple[str, str, int]]) -> bool:
    """Whether the runner's orchestrator is on the allowlist; an empty allowlist admits any."""
    if not origins:
        return True
    try:
        return origin(runner.orchestrator_url or "") in origins
    except ValueError:
        return False


def _record(runner: Runner) -> dict[str, Any]:
    """A runner's metadata, or nothing when it isn't a JSON object. Never raises."""
    try:
        value = json.loads(runner.metadata or "")
    except (ValueError, TypeError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def model_name(runner: Runner) -> str | None:
    """App names and opaque text are never model identities."""
    value = _record(runner).get("model_name")
    return value if isinstance(value, str) and value and value == value.strip() else None


def declared_endpoints(runner: Runner) -> frozenset[str] | None:
    """Endpoints in contract metadata, or None for the model-name-only form validated routes use."""
    endpoints = _record(runner).get("endpoints")
    return frozenset(endpoints) if isinstance(endpoints, dict) else None


def declares_path(runner: Runner, path: str) -> bool:
    """Model-name-only metadata declares nothing, so only an explicit contract can exclude."""
    declared = declared_endpoints(runner)
    return declared is None or any(
        name in PROFILES and PROFILES[name]["path"] == path for name in declared
    )


class ModelSelection:
    """Filter before the engine ranks/retries; never cross the requested app boundary."""

    def __init__(self, inner: "SelectionPolicy") -> None:
        self._inner = inner

    def order(self, candidates: "Sequence[Runner]", request: "JobRequest") -> "Sequence[Runner]":
        selected = [
            r
            for r in candidates
            if r.app == request.app
            and model_name(r) == request.model
            and declares_path(r, request.path)
            and (r.capacity_available is None or r.capacity_available > 0)
        ]
        ordered = self._inner.order(selected, request)
        if not ordered:
            raise NoCapacity("No eligible model runner")
        return ordered


class ProtocolSelection:
    def __init__(
        self, validated: SelectionPolicy, native: SelectionPolicy, sessions: SelectionPolicy
    ) -> None:
        self.validated, self.native, self.sessions = validated, native, sessions

    def order(self, candidates: Sequence[Runner], request: JobRequest) -> Sequence[Runner]:
        if request.mode == "session":
            # Discovery kept approved orchestrators; Core offers only the app's persistent runners.
            # A session's job names no model or path: its route says how to reach the runner.
            return self.sessions.order(candidates, request)
        policy = self.native if request.capability == NATIVE else self.validated
        return policy.order(candidates, request)
