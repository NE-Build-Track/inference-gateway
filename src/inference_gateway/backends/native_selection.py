"""Which runners may serve a native request: one rule for the backend and Builder Core's selection.

The operator trusts an orchestrator (`GATEWAY_APPROVED_ORCHESTRATORS`); its runners' metadata says
which endpoints they serve. Nothing here proves the declaration.
"""

from collections.abc import Sequence

from livepeer_builder import JobRequest, NoCapacity, Runner
from livepeer_builder.protocols import SelectionPolicy

from inference_gateway.adapters.runner_metadata import MAX_METADATA_BYTES, PROFILES, RunnerMetadata
from inference_gateway.backends.discovery import from_approved, origin


def contract(runner: Runner) -> RunnerMetadata | None:
    """The runner's `inference_contract: 1` record, or None for any other or malformed one."""
    raw = runner.metadata or ""
    if len(raw.encode()) > MAX_METADATA_BYTES:
        return None
    try:
        return RunnerMetadata.model_validate_json(raw)
    except ValueError:
        return None


def native_endpoints(runner: Runner, model: str) -> frozenset[str]:
    """The endpoints a runner declares for the model."""
    declared = contract(runner)
    if declared is None or declared.model_name != model:
        return frozenset()
    return frozenset(declared.endpoints)


class NativeEligibility:
    def __init__(self, approved_orchestrators: tuple[str, ...]) -> None:
        self._origins = frozenset(origin(url) for url in approved_orchestrators)

    def endpoints(self, runner: Runner, app: str, model: str) -> frozenset[str]:
        """The endpoints an approved orchestrator's runner declares for the model, busy or not."""
        if runner.app != app or not from_approved(runner, self._origins):
            return frozenset()
        return native_endpoints(runner, model)

    def admits(self, runner: Runner, app: str, model: str, endpoint: str) -> bool:
        """Free capacity must be reported: a native body is paid for before the runner reads it."""
        return (
            runner.capacity_available is not None
            and runner.capacity_available > 0
            and endpoint in self.endpoints(runner, app, model)
        )


class NativeSelection:
    """Applies the rule where Builder Core ranks and fails over, so neither can widen it."""

    def __init__(self, inner: SelectionPolicy, eligibility: NativeEligibility) -> None:
        self._inner = inner
        self._eligibility = eligibility

    def order(self, candidates: Sequence[Runner], request: JobRequest) -> Sequence[Runner]:
        endpoint = next((k for k, p in PROFILES.items() if p["path"] == request.path), None)
        if endpoint is None or request.method != "POST":
            raise NoCapacity("No admitted native endpoint")
        eligible = [
            r
            for r in candidates
            if self._eligibility.admits(r, request.app, request.model or "", endpoint)
        ]
        # A ranking policy must not widen the already admitted set.
        ordered = [r for r in self._inner.order(eligible, request) if r in eligible]
        if not ordered:
            raise NoCapacity("No admitted native runner")
        return ordered
