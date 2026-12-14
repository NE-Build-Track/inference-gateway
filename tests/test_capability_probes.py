"""Probe evidence must not turn accepted fields or outages into capability claims."""

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "probes", Path(__file__).parents[1] / "scripts/probe-livepeer-capabilities.py"
)
probes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probes)


@pytest.mark.parametrize(
    "feature",
    [
        "top_p",
        "top_k",
        "seed",
        "penalties",
        "hosted_tools",
        "audio_input",
        "reasoning_effort_low",
        "reasoning_budget",
    ],
)
def test_http_success_does_not_prove_semantic_support(feature):
    signals = {"done": True, "usage": True, "finish": True, "text": True}
    assert probes.classify(feature, signals, "hello")[0] == "inconclusive"


def test_missing_terminal_or_usage_is_unsupported_response():
    assert (
        probes.classify("baseline", {"done": True, "usage": False}, "hello")[0]
        == "Unsupported Response"
    )


def test_schema_probe_checks_actual_value():
    signals = {"done": True, "usage": True, "finish": True}
    assert probes.classify("structured_output", signals, '{"answer":"blue"}')[0] == "observed"
    assert (
        probes.classify("structured_output", signals, '{"answer":"red"}')[0]
        == "Unsupported Response"
    )


def test_reasoning_must_have_separate_content():
    signals = {"done": True, "usage": True, "finish": True, "reasoning": False}
    assert (
        probes.classify("reasoning", signals, "I think the answer is 391")[0]
        == "Unsupported Response"
    )


@pytest.mark.parametrize("terminal", [True, False])
async def test_probe_completes_or_disconnects_and_closes(terminal):
    from types import SimpleNamespace

    from inference_gateway.config import LivepeerSettings, ModelRoute

    class Stream:
        job = SimpleNamespace(id="fixture-job")
        status_code = 200
        content_type = "text/event-stream"
        complete_count = 0
        disconnected_count = 0
        closed = False
        iterator_closed = False

        def __aiter__(self):
            return self.iterate()

        async def iterate(self):
            try:
                yield (
                    b'data: {"choices":[{"delta":{"content":"hello"},"finish_reason":"stop"}],'
                    b'"usage":{"prompt_tokens":1,"completion_tokens":1}}\n\n'
                )
                if terminal:
                    yield b"data: [DONE]\n\n"
            finally:
                self.iterator_closed = True

        async def complete(self):
            self.complete_count += 1

        async def disconnected(self):
            self.disconnected_count += 1

        async def aclose(self):
            self.closed = True

    stream = Stream()

    class Streaming:
        async def stream(self, actor, request):
            assert request.max_attempts == 1
            return stream

    engine = SimpleNamespace(jobs=SimpleNamespace(streaming=Streaming()))
    route = ModelRoute(name="fake")
    result = await probes.probe(engine, LivepeerSettings(routes=(route,)), route, "baseline", {})
    assert result["status"] == ("observed" if terminal else "Unsupported Response")
    assert stream.complete_count == int(terminal)
    assert stream.disconnected_count == int(not terminal)
    assert stream.closed and stream.iterator_closed


def test_image_probe_uses_semantic_assertion():
    signals = {"done": True, "usage": True, "finish": True}
    assert probes.classify("image_input", signals, "Blue.")[0] == "observed"
    assert probes.classify("image_input", signals, "red")[0] == "Unsupported Response"


def test_audio_fixture_has_valid_header_and_duration():
    import base64
    import io
    import wave

    with wave.open(io.BytesIO(base64.b64decode(probes.audio_fixture()))) as audio:
        assert audio.getnframes() == audio.getframerate() == 16000
        assert audio.getsampwidth() == 2 and audio.getnchannels() == 1


async def test_a_probe_run_pays_as_its_own_actor_and_keeps_its_engine_database(
    tmp_path, monkeypatch
):
    """The gateway's actor is allotted in the gateway's own engine database. A probe that borrowed
    that actor with a fresh database would allot the gateway's amount from the grant again."""
    import logging
    import os
    from decimal import Decimal
    from types import SimpleNamespace

    from inference_gateway.config import LivepeerSettings

    gateway = LivepeerSettings(
        tenant_id="grant-1", actor_id="shared-application", allotment_usd=Decimal(5)
    )
    built = []

    async def build_engine(settings, policy):
        built.append(
            (
                settings.tenant_id,
                settings.actor_id,
                settings.allotment_usd,
                os.environ["LPB_DATABASE_URL"],
                os.environ["LPB_ENGINE_ID"],
            )
        )
        raise RuntimeError("stop before anything is paid")

    monkeypatch.setattr(probes, "load_livepeer_settings", lambda _: gateway)
    monkeypatch.setattr(probes, "load_policy", lambda _: None)
    monkeypatch.setattr(probes, "build_engine", build_engine)
    monkeypatch.setenv("LPB_DATABASE_URL", "sqlite+aiosqlite:////data/gateway-engine.db")
    monkeypatch.setenv("LPB_ENGINE_ID", "gateway")
    state = tmp_path / "state"
    options = SimpleNamespace(
        model=None,
        feature=None,
        baseline_report=None,
        output=str(tmp_path / "report.json"),
        state_dir=str(state),
        allotment_usd=Decimal("0.5"),
    )
    try:
        await probes.run(options)
        await probes.run(options)
    finally:
        logging.disable(logging.NOTSET)  # run() silences logging for the process
    database = "sqlite+aiosqlite:///" + str(state / "engine.db")
    assert (
        built == [("grant-1", "capability-probe", Decimal("0.5"), database, "capability-probe")] * 2
    )
    assert state.is_dir()


@pytest.mark.parametrize("text", ["0", "-1", "nan", "inf", "0.0000001", "five", ""])
def test_a_probe_allotment_must_be_a_positive_amount(text):
    import argparse

    with pytest.raises(argparse.ArgumentTypeError):
        probes.allotment(text)
