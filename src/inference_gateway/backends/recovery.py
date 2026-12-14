"""What a failed engine job means for the caller, read from Builder Core's own advice."""

from livepeer_builder import Job

from inference_gateway.core.backend import (
    BackendDeadline,
    BackendError,
    BackendUnavailable,
    QuotaExhausted,
    RequestRejected,
)


def job_error(job: Job) -> BackendError:
    """The error a client gets for a job that ended without an answer.

    Builder Core computes `recovery`, what is safe to do next, from the job's whole record (its
    D71), so the gateway keeps no list of failure kinds. The kind and reason only choose between
    errors that give the caller the same advice:

    - `retry`: nothing reached a runner and nothing was paid, so "unavailable" is true.
    - `admin`: the operator must allot, top up or re-authorize first. A spent allowance is the
      quota error whatever was paid; anything else is "unavailable" only when nothing was paid.
    - `check`: it may have run or been charged. Never "unavailable", which says a repeat is safe.
    - `fix_request`: the runner refused the request itself.
    - `final`, and anything the engine adds later: a plain failure.
    """
    failure = job.failure
    paid = bool(failure and failure.payment_sent) or any(a.payment_sent for a in job.attempts)
    match job.recovery:
        case "retry":
            return BackendUnavailable("Livepeer job unavailable; nothing ran")
        case "admin":
            if failure is not None and failure.reason == "allowance_exhausted":  # Core D58
                return QuotaExhausted("Livepeer allowance exhausted")
            if not paid:
                return BackendUnavailable("Livepeer job needs an operator action first")
        case "check":
            if failure is not None and failure.kind == "timeout":
                return BackendDeadline("Livepeer job deadline exceeded")
            return BackendError("Livepeer job outcome unknown")
        case "fix_request":
            return RequestRejected("Runner rejected the request")
    return BackendError("Livepeer job failed")
