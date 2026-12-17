"""Discovery and selection: what runners publish, and which of them serve a model."""

import pytest
from livepeer_builder import ActorContext, EngineSupply, JobRequest, NoCapacity
from livepeer_builder.services.discovery import MostCapacityFirst
from livepeer_builder.testing import (
    FakeEngine,
    ScriptedStreamTransport,
    StreamScript,
    make_engine,
    runner,
)
from runner_helpers import CHAT, allot, new_format_metadata, runner_metadata

from inference_gateway.backends.discovery import (
    NATIVE,
    FilteredDiscovery,
    ModelSelection,
    ProtocolSelection,
)
from inference_gateway.backends.livepeer import LivepeerBackend
from inference_gateway.backends.native_selection import NativeEligibility, NativeSelection
from inference_gateway.config import LivepeerSettings, ModelRoute
from inference_gateway.core.backend import BackendUnavailable
from inference_gateway.core.models import Generate, Message, Text

CHAT_PATH = "/v1/chat/completions"


def selection():
    return ModelSelection(MostCapacityFirst())


@pytest.mark.parametrize(
    "metadata",
    [
        None,
        "bad",
        "[]",
        "{}",
        '{"model_name":7}',
        '{"model_name":" gemma"}',
        "[" * 50000 + "]" * 50000,  # nested past the parser's limit
        new_format_metadata("gemma"),
    ],
)
async def test_a_record_that_names_no_model_excludes_only_its_runner(metadata):
    good = runner("chat", url="https://good", metadata=runner_metadata("gemma", CHAT))
    bad = runner("chat", url="https://bad", metadata=metadata)

    class Source:
        async def fetch(self):
            return (bad, good)

    found = await FilteredDiscovery(Source(), frozenset({"chat"}), ()).fetch()
    assert found == (bad, good)  # discovery hands runners on as they came; selection decides
    request = JobRequest(app="chat", model="gemma", path=CHAT_PATH)
    assert selection().order(found, request) == [good]
    with pytest.raises(NoCapacity):
        selection().order([bad], request)


def test_a_runner_that_only_names_its_model_serves_validated_routes_alone():
    named = runner("chat", metadata='{"model_name":"gemma"}')
    request = JobRequest(app="chat", model="gemma", path=CHAT_PATH)
    assert selection().order([named], request) == [named]
    with pytest.raises(NoCapacity):
        NativeSelection(MostCapacityFirst(), NativeEligibility(())).order([named], request)


def test_each_job_is_ranked_by_its_own_modes_rule():
    named = runner("chat", url="https://named", metadata='{"model_name":"gemma"}')
    native = runner("chat", url="https://native", metadata=runner_metadata("gemma"))
    policy = ProtocolSelection(
        selection(),
        NativeSelection(MostCapacityFirst(), NativeEligibility(())),
        MostCapacityFirst(),
    )
    validated = JobRequest(app="chat", model="gemma", path=CHAT_PATH)
    forwarded = validated.model_copy(update={"capability": NATIVE})
    assert set(r.url for r in policy.order([named, native], validated)) == {named.url, native.url}
    assert policy.order([named, native], forwarded) == [native]


def test_selection_filters_app_model_endpoint_and_capacity_before_ranking():
    right = runner(
        "chat", url="https://right", metadata=runner_metadata("gemma"), capacity_available=1
    )
    changes = {
        "wrong": {"metadata": runner_metadata("qwen"), "capacity_available": 100},
        "busy": {"capacity_available": 0},
        "other": {"app": "decision"},
        "responses": {"metadata": runner_metadata("gemma", ("responses",))},
        "decision": {"metadata": runner_metadata("gemma", ("systemone",))},
    }
    others = [right.model_copy(update={"url": f"https://{n}", **c}) for n, c in changes.items()]
    request = JobRequest(app="chat", model="gemma", path=CHAT_PATH)
    assert selection().order([*others, right], request) == [right]
    with pytest.raises(NoCapacity):
        selection().order(others, request)


async def test_catalog_deduplicates_models_and_excludes_invalid_busy_and_unapproved():

    candidates = [
        runner("chat", metadata=runner_metadata("gemma", CHAT), orchestrator_url="https://allowed"),
        runner("chat", metadata=runner_metadata("gemma", CHAT), orchestrator_url="https://allowed"),
        runner("chat", metadata=runner_metadata("qwen", CHAT), orchestrator_url="https://other"),
        runner("chat", metadata="{}", orchestrator_url="https://allowed"),
    ]
    engine = FakeEngine(streaming=True, runners=candidates)
    options = LivepeerSettings(
        routes=(
            ModelRoute(name="gemma", app="chat", mode="validated"),
            ModelRoute(name="qwen", app="chat", mode="validated"),
        ),
        approved_orchestrators=("https://allowed",),
    )
    backend = LivepeerBackend(engine, options)
    assert backend.models() == ("gemma",)
    with pytest.raises(BackendUnavailable):
        await anext(backend.stream(Generate("qwen", (Message("user", (Text("hi"),)),))))
    assert not engine.jobs.requests


async def test_injected_selection_real_engine_never_pays_wrong_model(tmp_path):
    chunks = (
        b'data: {"choices":[{"index":0,"delta":{"content":"hi"},"finish_reason":"stop"}],'
        b'"usage":{"prompt_tokens":2,"completion_tokens":1}}\n\n',
        b"data: [DONE]\n\n",
    )
    transport = ScriptedStreamTransport(opens=[StreamScript(events=list(chunks))])
    candidates = [
        runner(
            "chat", url="https://wrong", metadata=runner_metadata("qwen"), capacity_available=100
        ),
        runner(
            "chat", url="https://right", metadata=runner_metadata("gemma"), capacity_available=1
        ),
    ]
    async with make_engine(
        runners=candidates,
        supply=EngineSupply(transport=transport, selection=selection()),
    ) as engine:
        await allot(engine, "a")
        actor = ActorContext(
            actor_id="a", tenant_id="default", permissions=frozenset({"jobs.run", "jobs.read"})
        )
        stream = await engine.jobs.streaming.stream(
            actor, JobRequest(app="chat", model="gemma", path=CHAT_PATH)
        )
        async with stream:
            async for _ in stream:
                pass
        assert len(transport.calls) == 1
        assert transport.calls[0][0] == "https://right"


async def test_freshness_is_required_for_catalog_and_dispatch():

    engine = FakeEngine(
        streaming=True, runners=[runner("chat", metadata=runner_metadata("gemma", CHAT))]
    )
    health = engine.health()
    engine.health = lambda: health.model_copy(update={"discovery_fresh": False})
    backend = LivepeerBackend(
        engine, LivepeerSettings(routes=(ModelRoute(name="gemma", app="chat", mode="validated"),))
    )
    assert backend.models() == () and not backend.ready()
    with pytest.raises(BackendUnavailable):
        await anext(backend.stream(Generate("gemma", (Message("user", (Text("hi"),)),))))
    assert not engine.jobs.requests


async def test_no_matching_candidate_never_opens_paid_transport():
    transport = ScriptedStreamTransport(opens=[])
    async with make_engine(
        runners=[runner("chat", metadata=runner_metadata("qwen", CHAT))],
        supply=EngineSupply(transport=transport, selection=selection()),
    ) as engine:
        await allot(engine, "a")
        actor = ActorContext(
            actor_id="a", tenant_id="default", permissions=frozenset({"jobs.run", "jobs.read"})
        )
        with pytest.raises(NoCapacity):
            await engine.jobs.streaming.stream(
                actor, JobRequest(app="chat", model="gemma", path="/v1/responses")
            )
        jobs = await engine.jobs.list_jobs(actor)
        assert len(jobs) == 1 and jobs[0].state == "failed"
        assert not transport.calls and not jobs[0].attempts
        assert jobs[0].failure.payment_sent is False
