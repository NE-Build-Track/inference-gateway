"""A real runner's discovery record serves the default route, in both modes.

`fixtures/open-pool-qwen.json` is the record livepeer-discovery returned on 17 December 2026 for
`https://orch-eu-central.open-pool.com:443`, unchanged.
"""

import json
from pathlib import Path

import pytest
from livepeer_builder import JobRequest
from livepeer_builder.services.discovery import MostCapacityFirst
from livepeer_builder.testing import FakeEngine, Reply, runner

from inference_gateway.adapters.runner_metadata import PROFILES, RunnerMetadata
from inference_gateway.backends.discovery import (
    NATIVE,
    FilteredDiscovery,
    ModelSelection,
    ProtocolSelection,
)
from inference_gateway.backends.livepeer import LivepeerBackend
from inference_gateway.backends.native_livepeer import LivepeerNativeBackend
from inference_gateway.backends.native_selection import NativeEligibility, NativeSelection
from inference_gateway.config import LivepeerSettings
from inference_gateway.core.models import Finished, Generate, Message, Text

RECORD = json.loads((Path(__file__).parent / "fixtures/open-pool-qwen.json").read_text())
ORCHESTRATOR = "https://orch-eu-central.open-pool.com:443"
CHAT = ("chat_completions", "responses", "messages")
DEFAULT = LivepeerSettings(approved_orchestrators=(ORCHESTRATOR,))
(ROUTE,) = DEFAULT.routes


def live_runner(**changes):
    values = {
        "orchestrator_url": "https://orch-eu-central.open-pool.com",
        "metadata": RECORD["metadata"],
        "capacity_available": RECORD["capacity_available"],
        **changes,
    }
    return runner(RECORD["app"], RECORD["url"], **values)


def settings(mode):
    route = ROUTE.model_copy(update={"mode": mode})
    return DEFAULT.model_copy(update={"routes": (route,)})


VALIDATED = settings("validated")


def test_the_default_route_passes_the_message_through():
    assert ROUTE.mode == "native"


def test_its_metadata_is_read_whole():
    declared = RunnerMetadata.model_validate_json(RECORD["metadata"])
    assert (declared.runner_id, declared.model_name) == ("openpool-chat-qwen", ROUTE.name)
    assert set(declared.endpoints) == set(CHAT)


def test_it_serves_every_chat_endpoint_natively():
    backend = LivepeerNativeBackend(
        FakeEngine(streaming=True, runners=[live_runner()]), settings("native")
    )
    assert backend.models_for(CHAT) == backend.models() == (ROUTE.name,)
    assert all(backend.supports(ROUTE.name, endpoint) for endpoint in CHAT)
    assert not backend.supports(ROUTE.name, "systemone")


@pytest.mark.parametrize("endpoint", CHAT)
async def test_the_engine_selects_it_for_each_native_endpoint(endpoint):
    class Source:
        async def fetch(self):
            return (live_runner(),)

    found = await FilteredDiscovery(Source(), frozenset({ROUTE.app}), (ORCHESTRATOR,)).fetch()
    policy = ProtocolSelection(
        ModelSelection(MostCapacityFirst()),
        NativeSelection(MostCapacityFirst(), NativeEligibility((ORCHESTRATOR,))),
        MostCapacityFirst(),
    )
    job = JobRequest(
        app=ROUTE.app, model=ROUTE.name, path=PROFILES[endpoint]["path"], capability=NATIVE
    )
    assert policy.order(found, job) == [live_runner()]


async def test_it_serves_validated_chat():
    chunks = (
        b'data: {"choices":[{"index":0,"delta":{"content":"hi"},"finish_reason":"stop"}],'
        b'"usage":{"prompt_tokens":2,"completion_tokens":1}}\n\n',
        b"data: [DONE]\n\n",
    )
    path = PROFILES["chat_completions"]["path"]
    reply = Reply(content_type="text/event-stream", chunks=chunks)
    engine = FakeEngine(streaming=True, runners=[live_runner()], replies={(ROUTE.app, path): reply})
    backend = LivepeerBackend(engine, VALIDATED)
    assert backend.models() == (ROUTE.name,)
    request = Generate(ROUTE.name, (Message("user", (Text("hi"),)),))
    events = [event async for event in backend.stream(request)]
    assert isinstance(events[-1], Finished) and events[-1].output_tokens == 1
    job = JobRequest(app=ROUTE.app, model=ROUTE.name, path=path)
    assert ModelSelection(MostCapacityFirst()).order([live_runner()], job) == [live_runner()]


@pytest.mark.parametrize(
    "changes",
    [{"orchestrator_url": "https://orch.example"}, {"capacity_available": 0}, {"metadata": "{}"}],
)
def test_the_same_record_is_refused_off_the_allowlist_busy_or_unnamed(changes):
    engine = FakeEngine(streaming=True, runners=[live_runner(**changes)])
    assert LivepeerNativeBackend(engine, settings("native")).models() == ()
    assert LivepeerBackend(engine, VALIDATED).models() == ()
