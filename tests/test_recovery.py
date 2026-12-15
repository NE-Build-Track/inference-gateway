"""What a client is told about a failed job follows Builder Core's `recovery`, on both backends.

`FakeEngine` and `make_engine` end each job by the engine's own rules, so `Job.recovery` here is
what a deployed engine computes for the same record (Core D71).
"""

import json

import httpx
import pytest
from contract_helpers import CHAT, allot, approval, contract, envelope, policy, validated_backend
from livepeer_builder import (
    ActorContext,
    EngineError,
    EngineSupply,
    Job,
    JobRequest,
    NoCapacity,
    ProviderUnavailable,
    RunnerCallError,
)
from livepeer_builder.testing import (
    Fails,
    FakeEngine,
    Raises,
    Reply,
    ScriptedStreamTransport,
    make_engine,
    runner,
)

from inference_gateway.app import Settings, create_app
from inference_gateway.backends.approvals import FixedApprovals
from inference_gateway.backends.native_livepeer import LivepeerNativeBackend
from inference_gateway.backends.recovery import job_error
from inference_gateway.config import LivepeerSettings, ModelRoute
from inference_gateway.core.backend import BackendError, BackendUnavailable
from inference_gateway.core.models import Generate, Message, Text
from inference_gateway.core.native import NativeRequest

PATH = "/v1/chat/completions"
REVISION = "sha256:" + "c" * 64
BODY = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
SECRET = "upstream private detail"
READER = ActorContext(actor_id="shared-application", permissions=frozenset({"jobs.read"}))

# Each scripted failure, the recovery the engine computes for it, and what the client gets:
# status, OpenAI error type, public message of a validated route, and of a native one.
UNAVAILABLE = (503, "api_error", "Generation backend unavailable", "Native backend unavailable")
UNKNOWN = (502, "api_error", "Backend generation failed", "Native backend response failed")
FAILED = UNKNOWN  # the same wire answer; neither says a repeat is safe
DEADLINE = (504, "timeout_error", "Generation deadline exceeded", "Generation deadline exceeded")
QUOTA = (
    429,
    "insufficient_quota",
    "Generation allowance exhausted",
    "Generation allowance exhausted",
)
REJECTED = (
    400,
    "invalid_request_error",
    "Backend rejected the request",
    "Backend rejected the request",
)
CASES = [
    # retry: nothing reached a runner and nothing was paid.
    ("retry", Fails(kind="no_offering"), UNAVAILABLE),
    ("retry", Fails(kind="no_capacity"), UNAVAILABLE),
    ("retry", Fails(kind="refused", status_code=503), UNAVAILABLE),
    ("retry", Fails(kind="payment", status_code=None), UNAVAILABLE),
    # admin: the operator acts first. Unavailable only when nothing was paid.
    ("admin", Fails(kind="not_provisioned", status_code=None), UNAVAILABLE),
    ("admin", Fails(kind="payment", status_code=403, reason="not_authorized"), UNAVAILABLE),
    (
        "admin",
        Fails(kind="payment", status_code=403, reason="not_authorized", payment_sent=True),
        FAILED,
    ),
    ("admin", Fails(kind="payment", status_code=402, reason="allowance_exhausted"), QUOTA),
    (
        "admin",
        Fails(kind="payment", status_code=402, reason="allowance_exhausted", payment_sent=True),
        QUOTA,
    ),
    # check: it may have run or been charged, so never "unavailable".
    ("check", Fails(kind="unreachable", status_code=None), UNKNOWN),
    ("check", Fails(kind="unreachable", status_code=None, payment_sent=True), UNKNOWN),
    ("check", Fails(kind="payment_unknown", status_code=None, reason="signer_unknown"), UNKNOWN),
    ("check", Fails(kind="abandoned", status_code=None, payment_sent=True), UNKNOWN),
    ("check", Fails(kind="timeout", status_code=None), DEADLINE),
    ("check", Fails(kind="timeout", status_code=None, payment_sent=True), DEADLINE),
    # fix_request: the runner's own 4xx, also after payment.
    ("fix_request", Fails(kind="runner_rejected", status_code=422), REJECTED),
    ("fix_request", Fails(kind="runner_rejected", status_code=400, payment_sent=True), REJECTED),
    # final: it ran and failed, or was given up with nothing in doubt.
    ("final", Fails(kind="runner_error", status_code=500), FAILED),
    ("final", Fails(kind="runner_error", status_code=500, payment_sent=True), FAILED),
    ("final", Fails(kind="refused", status_code=503, payment_sent=True), FAILED),
    ("final", Fails(kind="abandoned", status_code=None), FAILED),
]


def case_id(value):
    if isinstance(value, Fails):
        paid = "paid" if value.payment_sent else "unpaid"
        return "-".join(filter(None, (value.kind, value.reason, paid)))
    return value if isinstance(value, str) else ""


def scripted(fails: Fails) -> Fails:
    return Fails(
        kind=fails.kind,
        message=SECRET,
        status_code=fails.status_code,
        payment_sent=fails.payment_sent,
        body=SECRET,
        reason=fails.reason,
    )


def chat_runner(name: str = "one"):
    # Builder Core keeps orchestrator_url only on the runner URL's origin (its D63).
    return runner(
        "chat",
        f"https://orch-{name}/apps/{name}/app",
        orchestrator_url=f"https://orch-{name}",
        metadata=envelope("m", CHAT, revision=REVISION, runner_id=name),
        capacity_available=1,
    )


def app_for(mode: str, engine):
    options = LivepeerSettings(routes=(ModelRoute(name="m", capability="chat", mode=mode),))
    if mode == "validated":
        return create_app(validated_backend(engine, options))

    async def factory(_settings, _policy):
        return engine

    granted = approval("https://orch-one", "one", "m", "chat_completions", revision=REVISION)
    return create_app(
        settings=Settings(backend="livepeer"),
        livepeer_settings=options,
        engine_factory=factory,
        runner_policy=policy(granted),
    )


async def only_job(engine) -> Job:
    jobs = await engine.jobs.list_jobs(READER)
    assert len(jobs) == 1
    return jobs[0]


@pytest.mark.parametrize("mode", ["validated", "native"])
@pytest.mark.parametrize("recovery,fails,expected", CASES, ids=case_id)
async def test_a_failed_job_is_answered_by_its_recovery(mode, recovery, fails, expected, caplog):
    caplog.set_level("WARNING", logger="inference_gateway.livepeer")
    status, kind, validated_message, native_message = expected
    engine = FakeEngine(
        streaming=True, runners=[chat_runner()], replies={("chat", PATH): scripted(fails)}
    )
    app = app_for(mode, engine)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(PATH, json=BODY)
    job = await only_job(engine)
    assert job.recovery == recovery  # the case is the one its label names
    assert response.status_code == status
    error = response.json()["error"]
    assert error["type"] == kind
    assert error["message"] == (validated_message if mode == "validated" else native_message)
    assert response.headers["x-should-retry"] == "false"
    assert SECRET not in response.text
    if recovery == "check" or job.state == "uncertain":
        assert status != 503  # a 503 says nothing ran
    assert len(engine.jobs.requests) == 1  # the gateway never retries
    if mode == "validated":
        # The 502 body does not tell `check` from `final`; the operator's log does.
        logged = json.loads(caplog.records[-1].getMessage())
        assert (logged["event"], logged["recovery"]) == ("livepeer_job_failed", recovery)
        assert logged["category"] == job.category and SECRET not in caplog.text


@pytest.mark.parametrize("recovery,fails,expected", CASES, ids=case_id)
async def test_the_anthropic_shape_carries_the_same_decision(recovery, fails, expected):
    status = expected[0]
    kinds = {
        400: "invalid_request_error",
        429: "rate_limit_error",
        502: "api_error",
        503: "api_error",
        504: "timeout_error",
    }
    engine = FakeEngine(
        streaming=True, runners=[chat_runner()], replies={("chat", PATH): scripted(fails)}
    )
    app = app_for("validated", engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/v1/messages",
            json={**BODY, "max_tokens": 16},
            headers={"anthropic-version": "2023-06-01"},
        )
    assert (await only_job(engine)).recovery == recovery
    assert response.status_code == status
    assert response.json()["type"] == "error"
    assert response.json()["error"]["type"] == kinds[status]
    assert SECRET not in response.text


async def test_a_failure_after_the_stream_opened_ends_it_with_an_error_frame():
    """Payment was decided when the stream opened, so the job is `check`: an error frame, and no
    success terminator."""
    chunk = {"choices": [{"index": 0, "delta": {"content": "partial"}, "finish_reason": None}]}
    reply = Reply(
        content_type="text/event-stream",
        chunks=(("data: " + json.dumps(chunk) + "\n\n").encode(), Fails(kind="runner_error")),
    )
    engine = FakeEngine(streaming=True, runners=[chat_runner()], replies={("chat", PATH): reply})
    app = app_for("validated", engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(PATH, json={**BODY, "stream": True})
    assert (await only_job(engine)).recovery == "check"
    assert response.status_code == 200
    assert '"error"' in response.text and "Backend generation failed" in response.text
    assert "[DONE]" not in response.text


def backends(engine, approvals=()):
    options = LivepeerSettings(routes=(ModelRoute(name="m", capability="chat"),))
    native_options = LivepeerSettings(
        routes=(ModelRoute(name="m", capability="chat", mode="native"),)
    )
    native = LivepeerNativeBackend(engine, native_options, contract(), FixedApprovals(approvals))
    return validated_backend(engine, options), native


async def run(mode: str, engine, approvals=()) -> BackendError:
    """Sends one request through a backend and returns the error it raises."""
    validated, native = backends(engine, approvals)
    with pytest.raises(BackendError) as caught:
        if mode == "validated":
            request = Generate("m", (Message("user", (Text("hi"),)),), request_id="req_recovery")
            async for _ in validated.stream(request):
                pass
        else:
            body = json.dumps(BODY).encode()
            await native.open(
                NativeRequest("req_recovery", "m", "chat_completions", PATH, b"", (), body, False)
            )
    return caught.value


REAL = [
    # Every runner refused the connection: nothing was sent, so a repeat is safe.
    (
        "retry",
        [
            RunnerCallError("not_connected", SECRET, payment_sent=False),
            RunnerCallError("not_connected", SECRET, payment_sent=False),
        ],
        BackendUnavailable,
    ),
    # A runner dropped the request after it went out, then the other refused: the first may have
    # run it. The job fails `refused`, which a list of kinds read as "unavailable".
    (
        "check",
        [
            RunnerCallError("unreachable", SECRET, payment_sent=False),
            RunnerCallError("refused", SECRET, payment_sent=False, status_code=503),
        ],
        BackendError,
    ),
    # Paid, refused, failed over, refused again: the money is spent and nothing is in doubt.
    (
        "final",
        [
            RunnerCallError(
                "refused", SECRET, payment_sent=True, manifest_ids=("m-1",), status_code=503
            ),
            RunnerCallError("refused", SECRET, payment_sent=False, status_code=503),
        ],
        BackendError,
    ),
]


@pytest.mark.parametrize("mode", ["validated", "native"])
@pytest.mark.parametrize("recovery,steps,error", REAL, ids=[case[0] for case in REAL])
async def test_the_real_engine_decides_recovery_across_attempts(mode, recovery, steps, error):
    transport = ScriptedStreamTransport(opens=list(steps))
    approvals = tuple(
        approval(f"https://orch-{name}", name, "m", "chat_completions", revision=REVISION)
        for name in ("one", "two")
    )
    async with make_engine(
        runners=[chat_runner("one"), chat_runner("two")],
        supply=EngineSupply(transport=transport),
        max_paid_attempts=2,
    ) as engine:
        await allot(engine)
        raised = await run(mode, engine, approvals)
        job = await only_job(engine)
        assert len(job.attempts) == 2 and job.recovery == recovery
        assert type(raised) is error
        assert SECRET not in str(raised) and SECRET not in raised.public_message
        assert len(transport.calls) == 2  # the engine's failover; the gateway added none


@pytest.mark.parametrize("mode", ["validated", "native"])
async def test_an_actor_without_an_allocation_is_unavailable_until_the_operator_allots(mode):
    transport = ScriptedStreamTransport(opens=[])
    granted = approval("https://orch-one", "one", "m", "chat_completions", revision=REVISION)
    async with make_engine(
        runners=[chat_runner()], supply=EngineSupply(transport=transport)
    ) as engine:
        raised = await run(mode, engine, (granted,))
        job = await only_job(engine)
        assert (job.failure.kind, job.category, job.recovery) == (
            "not_provisioned",
            "payment",
            "admin",
        )
        assert type(raised) is BackendUnavailable
        assert not transport.calls  # no runner was called and nothing was paid


@pytest.mark.parametrize(
    "mode,error,status",
    [
        ("validated", NoCapacity(SECRET), 503),  # the engine's admission limit, before any payment
        ("validated", ProviderUnavailable(SECRET), 503),
        ("validated", EngineError(SECRET), 502),  # as before the repin
        # The native route has always answered 503 here: no job exists, so nothing was paid.
        ("native", NoCapacity(SECRET), 503),
        ("native", ProviderUnavailable(SECRET), 503),
        ("native", EngineError(SECRET), 503),
    ],
    ids=[
        "validated-no-capacity",
        "validated-provider-unavailable",
        "validated-engine-error",
        "native-no-capacity",
        "native-provider-unavailable",
        "native-engine-error",
    ],
)
async def test_an_engine_error_with_no_job_keeps_each_routes_answer(mode, error, status):
    engine = FakeEngine(
        streaming=True, runners=[chat_runner()], replies={("chat", PATH): Raises(error)}
    )
    app = app_for(mode, engine)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(PATH, json=BODY)
    assert response.status_code == status
    assert SECRET not in response.text


async def test_a_job_with_no_recovery_is_a_plain_failure_never_unavailable():
    """A value this mapping does not know, such as one a later engine adds, must not invite a
    repeat: only `retry`, and `admin` with nothing paid, say that nothing ran."""
    engine = FakeEngine(runners=[chat_runner()], replies={("chat", PATH): Reply()})
    actor = ActorContext(actor_id="shared-application", permissions=frozenset({"jobs.run"}))
    job = (await engine.jobs.run(actor, JobRequest(app="chat", path=PATH))).job
    assert job.recovery is None
    assert type(job_error(job)) is BackendError
