import asyncio
import json
from dataclasses import replace

import pytest
from livepeer_builder import JobRequest, NoCapacity
from livepeer_builder.services.discovery import MostCapacityFirst
from livepeer_builder.testing import runner
from runner_helpers import allot, new_format_metadata, runner_metadata

from inference_gateway.adapters.native_request import InvalidNativeRequest, envelope
from inference_gateway.adapters.native_usage import UsageObserver
from inference_gateway.backends.discovery import NATIVE, FilteredDiscovery
from inference_gateway.backends.native_selection import NativeEligibility, NativeSelection
from inference_gateway.core.backend import BackendError
from inference_gateway.native import forward

NATIVE_CHAT = JobRequest(app="chat", model="m", path="/v1/chat/completions", capability=NATIVE)


def selection(*orchestrators):
    return NativeSelection(MostCapacityFirst(), NativeEligibility(orchestrators))


def request(body=b'{ "model":"m", "unknown":{"future":true}, "stream":false }', **kw):
    return envelope(body, path="/v1/chat/completions", request_id="r", **kw)


def test_envelope_retains_bytes_and_filters_credentials():
    raw = b'{ "model":"m", "tools":[{"strict":true,"parameters":{"$ref":"#/$defs/X"}}] }'
    value = request(
        raw,
        headers=[
            ("Authorization", "secret"),
            ("X-Api-Key", "secret"),
            ("Livepeer-Session", "secret"),
            ("Anthropic-Beta", "future"),
            ("Content-Type", "application/json"),
        ],
    )
    assert value.body is raw
    assert value.headers == (("anthropic-beta", "future"), ("content-type", "application/json"))


@pytest.mark.parametrize(
    "raw",
    [
        b'{"model":"m","model":"n"}',
        b'{"model":"m","stream":1}',
        b'{"model":"m","stream":true,"stream_options":1}',
        b'{"model":"m","stream":true,"stream_options":{"include_usage":1}}',
        b'{"model":"m","x":NaN}',
        b"[]",
        b'{"model":" m"}',
    ],
)
def test_ambiguous_envelopes_fail(raw):
    with pytest.raises(InvalidNativeRequest):
        request(raw)


def test_a_stateless_response_and_a_metered_stream_pass_as_sent():
    body = b'{"model":"m","store":false,"new_field":42}'
    assert envelope(body, path="/v1/responses", request_id="r").body is body
    with pytest.raises(InvalidNativeRequest):
        envelope(b'{"model":"m","store":"no"}', path="/v1/responses", request_id="r")
    assert request(b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}').streaming
    with pytest.raises(InvalidNativeRequest):
        request(query=b"api_key=secret")
    assert (
        request(headers=[("Connection", "anthropic-beta"), ("Anthropic-Beta", "x")]).headers == ()
    )


def supply():
    # On the orchestrator's origin: Core's discovery reader keeps orchestrator_url only there.
    return runner(
        "chat",
        "https://orch/apps/one/app",
        orchestrator_url="https://orch",
        metadata=runner_metadata("m"),
        capacity_available=1,
    )


def test_selection_needs_the_app_model_endpoint_origin_and_free_capacity():
    r = supply()
    assert selection().order([r], NATIVE_CHAT) == [r]  # no allowlist admits any orchestrator
    assert selection("https://orch:443").order([r], NATIVE_CHAT) == [r]
    with pytest.raises(NoCapacity):
        selection("https://elsewhere").order([r], NATIVE_CHAT)
    for change in [
        {"app": "other"},
        {"orchestrator_url": None},
        {"capacity_available": 0},
        {"capacity_available": None},
        {"metadata": runner_metadata("other")},
        {"metadata": runner_metadata("m", ("responses",))},
    ]:
        with pytest.raises(NoCapacity):
            selection("https://orch").order([r.model_copy(update=change)], NATIVE_CHAT)
    for change in [{"path": "/admin"}, {"path": "/v1/responses"}, {"model": "other"}]:
        with pytest.raises(NoCapacity):
            selection().order([r], NATIVE_CHAT.model_copy(update=change))


@pytest.mark.parametrize(
    "metadata",
    [
        None,
        "",
        "opaque",
        "[]",
        "[" * 1000,
        '{"model_name":"m"}',  # names the model but declares no endpoint
        new_format_metadata("m"),
        runner_metadata("m", inference_contract=2),
        runner_metadata("m", admission="private"),
        runner_metadata("m").replace("openai.chat.v1", "openai.chat.v2"),
        runner_metadata("m").replace("/v1/chat/completions", "/admin"),
    ],
)
def test_a_runner_without_a_valid_declaration_is_ignored(metadata):
    good = supply()
    bad = good.model_copy(update={"metadata": metadata, "capacity_available": 100})
    assert selection().order([bad, good], NATIVE_CHAT) == [good]
    with pytest.raises(NoCapacity):
        selection().order([bad], NATIVE_CHAT)


def test_the_metadata_limit_is_exactly_1024_bytes():
    fits = runner_metadata("m") + " " * (1024 - len(runner_metadata("m")))
    candidate = supply().model_copy(update={"metadata": fits})
    assert selection().order([candidate], NATIVE_CHAT)
    with pytest.raises(NoCapacity):
        selection().order([candidate.model_copy(update={"metadata": fits + " "})], NATIVE_CHAT)


def test_a_ranking_policy_cannot_widen_the_admitted_set():
    r = supply()
    busy = r.model_copy(update={"capacity_available": 0})

    class Widening:
        def order(self, candidates, request):
            return [busy, *candidates]

    policy = NativeSelection(Widening(), NativeEligibility(()))
    assert policy.order([r, busy], NATIVE_CHAT) == [r]


def sse(data):
    return b"data: " + json.dumps(data).encode() + b"\r\n\r\n"


CHAT = (
    sse(
        {
            "choices": [],
            "usage": {
                "prompt_tokens": 5,
                "completion_tokens": 3,
                "prompt_tokens_details": {"cached_tokens": 2},
            },
        }
    )
    + b"data: [DONE]\n\n"
)
RESPONSES = sse(
    {
        "type": "response.completed",
        "response": {
            "usage": {
                "input_tokens": 5,
                "output_tokens": 3,
                "input_tokens_details": {"cached_tokens": 2},
            }
        },
    }
)
MESSAGES = (
    sse(
        {
            "type": "message_start",
            "message": {
                "usage": {
                    "input_tokens": 2,
                    "cache_read_input_tokens": 2,
                    "cache_creation_input_tokens": 1,
                    "output_tokens": 1,
                }
            },
        }
    )
    + sse({"type": "content_block_delta", "delta": {"future": "é"}})
    + sse({"type": "message_delta", "usage": {"output_tokens": 3}})
    + sse({"type": "message_stop"})
)


@pytest.mark.parametrize(
    "endpoint,raw", [("chat_completions", CHAT), ("responses", RESPONSES), ("messages", MESSAGES)]
)
def test_usage_handles_every_byte_boundary_without_rewriting(endpoint, raw):
    observer = UsageObserver(endpoint, True)
    assert b"".join(observer.feed(bytes([byte])) for byte in raw) == raw
    value = observer.finish()
    assert (value.input_tokens, value.output_tokens, value.cached_input_tokens) == (5, 3, 2)


def test_null_anthropic_counts_mean_absent_or_unchanged():
    """The SDK lets every cache count be null, and the input count of a message_delta."""
    empty = {"cache_read_input_tokens": None, "cache_creation_input_tokens": None}
    unary = UsageObserver("messages", False)
    unary.feed(json.dumps({"usage": {"input_tokens": 5, "output_tokens": 3, **empty}}).encode())
    assert unary.finish().input_tokens == 5

    start = {"input_tokens": 5, "output_tokens": 0, **empty, "cache_read_input_tokens": 4}
    streamed = UsageObserver("messages", True)
    for event in (
        {"type": "message_start", "message": {"usage": start}},
        {"type": "message_delta", "usage": {"input_tokens": None, "output_tokens": 3, **empty}},
        {"type": "message_stop"},
    ):
        streamed.feed(sse(event))
    usage = streamed.finish()
    assert (usage.input_tokens, usage.cached_input_tokens, usage.output_tokens) == (9, 4, 3)


def test_messages_final_usage_replaces_preliminary_input_counts():
    raw = (
        sse(
            {"type": "message_start", "message": {"usage": {"input_tokens": 7, "output_tokens": 0}}}
        )
        + sse(
            {
                "type": "message_delta",
                "usage": {"input_tokens": 11, "cache_read_input_tokens": 24, "output_tokens": 10},
            }
        )
        + sse({"type": "message_stop"})
    )
    observer = UsageObserver("messages", True)
    assert b"".join(observer.feed(bytes([byte])) for byte in raw) == raw
    value = observer.finish()
    assert (value.input_tokens, value.output_tokens, value.cached_input_tokens) == (35, 10, 24)


@pytest.mark.parametrize(
    "raw",
    [
        b"data: [DONE]\n\n",
        CHAT[:-2],
        CHAT + CHAT,
        sse({"usage": {"prompt_tokens": True, "completion_tokens": 1}}),
    ],
)
def test_invalid_or_missing_usage_is_not_success(raw):
    o = UsageObserver("chat_completions", True)
    with pytest.raises(BackendError):
        o.feed(raw)
        o.finish()


class Stream:
    status_code = 200
    headers = (("content-type", "text/event-stream"), ("set-cookie", "secret"))
    job_id = "j"

    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = self.completed = self.disconnected_count = 0

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk

    async def complete(self):
        self.completed += 1

    async def disconnected(self):
        self.disconnected_count += 1

    async def aclose(self):
        self.closed += 1


class Backend:
    async def report_usage(self, job_id, usage):
        pass

    def __init__(self, stream):
        self.stream = stream
        self.calls = []

    async def open(self, req):
        self.calls.append(req)
        return self.stream


async def test_forwarding_accounts_once_and_closes_without_rewriting():
    stream = Stream([CHAT[:15], CHAT[15:]])
    backend = Backend(stream)
    req = request(b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}')
    jobs = []
    measured = []
    outcomes = []
    async with forward(
        backend,
        req,
        bind_job=lambda *v: jobs.append(v),
        record_usage=lambda *v, measured=measured: measured.append(v),
        record_outcome=lambda *v, outcomes=outcomes: outcomes.append(v),
    ) as delivery:
        assert delivery.headers == (("content-type", "text/event-stream"),)
        assert b"".join([part async for part in delivery.body]) == CHAT
    assert backend.calls == [req] and jobs == [("r", "j")]
    assert len(measured) == 1 and outcomes == [("r", "succeeded")]
    assert (stream.completed, stream.closed, stream.disconnected_count) == (1, 1, 0)


async def test_usage_beside_an_error_event_is_a_failed_outcome():
    """Measured usage alone isn't success."""
    chunks = [sse({"error": {"message": "fixture"}, "choices": []}), CHAT]
    measured, outcomes, seen = await observe(chunks)
    assert seen == chunks
    assert len(measured) == 1 and outcomes == ["failed"]


async def test_close_before_body_and_missing_usage_keep_failure():
    for consume in [False, True]:
        stream = Stream([b"data: [DONE]\n\n"])
        outcomes = []
        measured = []
        try:
            async with forward(
                Backend(stream),
                request(),
                bind_job=lambda *v: None,
                record_usage=lambda *v, measured=measured: measured.append(v),
                record_outcome=lambda *v, outcomes=outcomes: outcomes.append(v),
            ) as delivery:
                if consume:
                    _ = [part async for part in delivery.body]
        except BackendError:
            pass
        assert stream.closed == 1 and stream.completed == 0 and stream.disconnected_count == 1
        assert not measured and outcomes == [("r", "failed")]


async def test_client_cancellation_closes_and_records_disconnect():
    entered = asyncio.Event()
    stream = Stream([])
    outcomes = []

    async def serve():
        async with forward(
            Backend(stream),
            request(),
            bind_job=lambda *v: None,
            record_usage=lambda *v: None,
            record_outcome=lambda *v, outcomes=outcomes: outcomes.append(v),
        ):
            entered.set()
            await asyncio.Future()

    task = asyncio.create_task(serve())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert outcomes == [("r", "disconnected")]
    assert stream.closed == stream.disconnected_count == 1


async def test_deadline_covers_downstream_wait_and_closes():
    stream = Stream([])
    outcomes = []
    with pytest.raises(TimeoutError):
        async with forward(
            Backend(stream),
            request(),
            bind_job=lambda *v: None,
            record_usage=lambda *v: None,
            record_outcome=lambda *v, outcomes=outcomes: outcomes.append(v),
            deadline_seconds=0.01,
        ):
            await asyncio.Future()
    assert outcomes == [("r", "failed")]
    assert stream.closed == stream.disconnected_count == 1


async def test_provider_error_status_and_body_are_preserved():
    raw = b'{ "error": {"code":"future_error", "detail":"runtime"} }'
    stream = Stream([raw])
    stream.status_code = 429
    measured = []
    outcomes = []
    async with forward(
        Backend(stream),
        request(),
        bind_job=lambda *v: None,
        record_usage=lambda *v, measured=measured: measured.append(v),
        record_outcome=lambda *v, outcomes=outcomes: outcomes.append(v),
    ) as delivery:
        assert delivery.status_code == 429
        assert b"".join([p async for p in delivery.body]) == raw
    assert not measured and outcomes == [("r", "failed")]
    assert stream.completed == 0 and stream.closed == 1


async def test_callback_failure_still_releases_opened_stream():
    stream = Stream([])

    def broken(*args):
        raise RuntimeError("ledger unavailable")

    with pytest.raises(RuntimeError):
        async with forward(
            Backend(stream),
            request(),
            bind_job=broken,
            record_usage=lambda *v: None,
            record_outcome=lambda *v: None,
        ):
            pytest.fail("binding failed before delivery")
    assert stream.closed == stream.disconnected_count == 1


def test_usage_observation_limits_and_failed_terminal_preserve_measurement():
    o = UsageObserver("responses", True)
    o.feed(
        sse(
            {
                "type": "response.incomplete",
                "response": {"usage": {"input_tokens": 1, "output_tokens": 2}},
            }
        )
    )
    with pytest.raises(BackendError):
        o.finish()
    assert o.measured.input_tokens == 1
    for streaming in [True, False]:
        observer = UsageObserver("chat_completions", streaming, limit=4)
        with pytest.raises(BackendError):
            observer.feed(b"12345")


@pytest.mark.parametrize(
    "endpoint,raw",
    [
        ("chat_completions", {"usage": {"prompt_tokens": 5, "completion_tokens": 3}}),
        (
            "chat_completions",
            {"usage": {"prompt_tokens": 5, "completion_tokens": 3, "prompt_tokens_details": None}},
        ),
        (
            "responses",
            {
                "status": "completed",
                "usage": {"input_tokens": 5, "output_tokens": 3, "input_tokens_details": None},
            },
        ),
        ("responses", {"status": "completed", "usage": {"input_tokens": 5, "output_tokens": 3}}),
        ("messages", {"usage": {"input_tokens": 5, "output_tokens": 3}}),
    ],
)
def test_unary_usage_keeps_payload_bytes(endpoint, raw):
    body = json.dumps(raw).encode()
    observer = UsageObserver(endpoint, False)
    assert observer.feed(body) is body
    assert observer.finish().output_tokens == 3


@pytest.mark.parametrize("details", [False, [], "", {"cached_tokens": None}])
def test_optional_usage_details_still_reject_malformed_values(details):
    observer = UsageObserver("chat_completions", False)
    observer.feed(
        json.dumps(
            {
                "usage": {
                    "prompt_tokens": 5,
                    "completion_tokens": 3,
                    "prompt_tokens_details": details,
                }
            }
        ).encode()
    )
    with pytest.raises(BackendError):
        observer.finish()


@pytest.mark.parametrize("status", [200, 400])
async def test_native_selection_embeds_in_real_engine_before_transport(status):
    from livepeer_builder import ActorContext, EngineSupply
    from livepeer_builder.testing import ScriptedStreamTransport, StreamScript, make_engine

    right = supply()
    wrong = right.model_copy(
        update={
            "url": "https://orch/apps/wrong/app",
            "metadata": runner_metadata("m", ("responses",)),
            "capacity_available": 100,
        }
    )

    def decorate(parts):
        return replace(
            parts,
            discovery_source=FilteredDiscovery(
                parts.discovery_source, frozenset({"chat"}), ("https://orch",)
            ),
        )

    transport = ScriptedStreamTransport(
        opens=[
            StreamScript(
                events=[CHAT if status == 200 else b'{"error":"fixture"}'],
                status_code=status,
                content_type="text/event-stream" if status == 200 else "application/json",
            )
        ]
    )
    async with make_engine(
        runners=[wrong, right],
        decorate=decorate,
        supply=EngineSupply(transport=transport, selection=selection("https://orch")),
    ) as engine:
        await allot(engine, "a")
        actor = ActorContext(
            actor_id="a", tenant_id="default", permissions=frozenset({"jobs.run", "jobs.read"})
        )
        stream = await engine.jobs.streaming.stream(
            actor,
            NATIVE_CHAT.model_copy(update={"return_http_errors": True}),
        )
        async with stream:
            async for _ in stream:
                pass
        assert len(transport.calls) == 1 and transport.calls[0][0] == right.url
        job = await engine.jobs.get(actor, stream.job.id)
        assert len(job.attempts) == 1 and job.attempts[0].payment_sent
        assert job.state == ("succeeded" if status == 200 else "failed")
        assert stream.status_code == status


def test_native_image_counts_toward_request_size_limit():
    raw = json.dumps(
        {
            "model": "m",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": "data:image/png;base64," + "A" * 1000},
                        }
                    ],
                }
            ],
        }
    ).encode()
    with pytest.raises(InvalidNativeRequest, match="oversized request"):
        request(raw, max_bytes=len(raw) - 1)
    assert request(raw, max_bytes=len(raw)).body is raw


def chat_usage(completion, prompt=5, **details):
    usage = {"prompt_tokens": prompt, "completion_tokens": completion, **details}
    return sse({"choices": [], "usage": usage})


async def observe(chunks, *, take=None):
    """Forwards a chat stream, reading `take` chunks or all; returns usage writes and outcomes."""
    stream = Stream(chunks)
    measured, outcomes, seen = [], [], []
    try:
        async with forward(
            Backend(stream),
            request(b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}'),
            bind_job=lambda *v: None,
            record_usage=lambda _, usage: measured.append(
                (usage.input_tokens, usage.output_tokens, usage.cached_input_tokens)
            ),
            record_outcome=lambda _, outcome: outcomes.append(outcome),
        ) as delivery:
            async for part in delivery.body:
                seen.append(part)
                if len(seen) == take:
                    break
    except BackendError:
        pass
    assert stream.closed == 1
    return measured, outcomes, seen


async def test_usage_on_every_chat_chunk_is_cumulative_and_charged_once():
    chunks = [
        chat_usage(1),
        chat_usage(2),
        chat_usage(900, prompt_tokens_details={"cached_tokens": 4}),
        b"data: [DONE]\n\n",
    ]
    measured, outcomes, seen = await observe(chunks)
    assert seen == chunks
    assert measured == [(5, 900, 4)] and outcomes == ["succeeded"]


async def test_the_last_chat_usage_is_kept_when_the_stream_is_left_or_cut():
    chunks = [chat_usage(1), chat_usage(2), chat_usage(900), b"data: [DONE]\n\n"]
    measured, outcomes, _ = await observe(chunks, take=2)
    assert measured == [(5, 2, 0)] and outcomes == ["failed"]
    measured, outcomes, _ = await observe(chunks[:2])  # the runner ends without [DONE]
    assert measured == [(5, 2, 0)] and outcomes == ["failed"]


@pytest.mark.parametrize(
    "contradiction",
    [
        chat_usage(6),
        chat_usage(8, prompt=4),
        chat_usage(8, prompt_tokens_details={"cached_tokens": 1}),
        chat_usage(8, prompt_tokens_details={"cached_tokens": 6}),
        chat_usage(True),
    ],
    ids=["output-falls", "input-falls", "cached-falls", "cached-over-input", "malformed"],
)
async def test_contradictory_chat_usage_fails_and_keeps_the_last_measurement(contradiction):
    first = chat_usage(7, prompt_tokens_details={"cached_tokens": 2})
    measured, outcomes, seen = await observe([first, contradiction, b"data: [DONE]\n\n"])
    assert seen == [first]
    assert measured == [(5, 7, 2)] and outcomes == ["failed"]


@pytest.mark.parametrize("count,kept", [(10_000_000, True), (10_000_001, False), (10**20, False)])
async def test_an_impossible_count_is_delivered_but_never_charged_or_reported(count, kept, caplog):
    reports = []

    class Reporting(Backend):
        async def report_usage(self, job_id, usage):
            reports.append(usage.input_tokens)

    raw = chat_usage(3, prompt=count) + b"data: [DONE]\n\n"
    measured, outcomes = [], []
    async with forward(
        Reporting(Stream([raw])),
        request(b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}'),
        bind_job=lambda *v: None,
        record_usage=lambda _, usage: measured.append(usage.input_tokens),
        record_outcome=lambda _, outcome: outcomes.append(outcome),
    ) as delivery:
        assert b"".join([part async for part in delivery.body]) == raw
    assert outcomes == ["succeeded"]
    assert measured == reports == ([count] if kept else [])
    assert ("impossible_token_count request_id=r" in caplog.text) != kept


@pytest.mark.parametrize(
    "usage,charged",
    [
        ({"input_tokens": 5, "output_tokens": 0}, [(5, 0, 0)]),
        ({"input_tokens": 5, "cache_read_input_tokens": 4, "output_tokens": 1}, [(9, 1, 4)]),
        ({"input_tokens": 0, "output_tokens": 0}, []),  # Not counted yet.
        ({"input_tokens": "5"}, []),
    ],
)
@pytest.mark.parametrize("leaves", [True, False])
async def test_leaving_a_message_early_costs_its_reported_input(usage, charged, leaves):
    start = json.dumps({"type": "message_start", "message": {"usage": usage}}).encode()
    measured, outcomes, reading = [], [], asyncio.Event()

    async def serve():
        async with forward(
            Backend(Stream([b"data: " + start + b"\n\n"])),
            envelope(b'{"model":"m","stream":true}', path="/v1/messages", request_id="r"),
            bind_job=lambda *v: None,
            record_usage=lambda _, u: measured.append(
                (u.input_tokens, u.output_tokens, u.cached_input_tokens)
            ),
            record_outcome=lambda _, outcome: outcomes.append(outcome),
        ) as delivery:
            await anext(delivery.body)
            if not leaves:
                await anext(delivery.body)  # The runner's stream is cut instead.
            reading.set()
            await asyncio.Future()

    task = asyncio.create_task(serve())
    if leaves:
        await reading.wait()
        task.cancel()
    with pytest.raises(asyncio.CancelledError if leaves else BackendError):
        await task
    assert measured == (charged if leaves else [])
    assert outcomes == ["disconnected" if leaves else "failed"]


async def test_a_disconnect_records_the_last_chat_usage():
    entered = asyncio.Event()
    measured, outcomes = [], []

    async def serve():
        async with forward(
            Backend(Stream([chat_usage(1), chat_usage(40)])),
            request(b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}'),
            bind_job=lambda *v: None,
            record_usage=lambda _, usage: measured.append(usage.output_tokens),
            record_outcome=lambda _, outcome: outcomes.append(outcome),
        ) as delivery:
            await anext(delivery.body)
            await anext(delivery.body)
            entered.set()
            await asyncio.Future()

    task = asyncio.create_task(serve())
    await asyncio.wait_for(entered.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert measured == [40] and outcomes == ["disconnected"]


@pytest.mark.parametrize(
    "path, answer, outcome, charged",
    [
        ("chat/completions", [CHAT], "succeeded", 1),
        ("chat/completions", [CHAT, b": still here\n\n"], "succeeded", 1),
        ("responses", [RESPONSES], "succeeded", 1),
        ("messages", [MESSAGES], "succeeded", 1),
        ("chat/completions", [sse({"error": {"message": "x"}}), CHAT], "failed", 1),
        ("chat/completions", [b"data: [DONE]\n\n"], "failed", 0),  # What it used is missing.
        ("chat/completions", [CHAT.removesuffix(b"data: [DONE]\n\n")], "disconnected", 1),
    ],
)
async def test_a_client_that_hangs_up_at_the_end_marker_has_not_left_early(
    path, answer, outcome, charged
):
    """OpenAI's SDK for JavaScript does that. A runner may close its stream a little later."""
    waiting = asyncio.Event()

    class Open(Stream):
        async def __aiter__(self):
            for chunk in self.chunks:
                yield chunk
            waiting.set()
            await asyncio.Future()

    stream, measured, outcomes = Open(answer), [], []
    asked = json.dumps({"model": "m", "stream": True, "max_tokens": 9}).encode()

    async def serve():
        async with forward(
            Backend(stream),
            envelope(asked, path=f"/v1/{path}", request_id="r"),
            bind_job=lambda *v: None,
            record_usage=lambda _, usage: measured.append(usage),
            record_outcome=lambda _, how: outcomes.append(how),
        ) as delivery:
            async for _ in delivery.body:
                pass

    task = asyncio.create_task(serve())
    await asyncio.wait_for(waiting.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    done = outcome == "succeeded"
    assert outcomes == [outcome] and len(measured) == charged
    assert (stream.completed, stream.disconnected_count, stream.closed) == (done, not done, 1)


def test_only_beta_true_on_messages_is_an_admitted_query():
    body = b'{"model":"m","max_tokens":1}'

    def read(path, query):
        return envelope(body, path=path, request_id="r", query=query)

    admitted = read("/v1/messages", b"beta=true")
    assert admitted.path == "/v1/messages" and admitted.query == b""  # dropped, not forwarded
    for query in (b"beta=false", b"beta=True", b"beta=true&", b"beta=true&api_key=x", b"beta"):
        with pytest.raises(InvalidNativeRequest):
            read("/v1/messages", query)
    for path in ("/v1/chat/completions", "/v1/systemone"):
        with pytest.raises(InvalidNativeRequest):
            read(path, b"beta=true")
