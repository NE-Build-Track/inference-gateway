import json
from dataclasses import replace

import pytest
from contract_helpers import allot, approval, contract
from contract_helpers import envelope as runner_envelope
from livepeer_builder import JobRequest, NoCapacity
from livepeer_builder.services.discovery import MostCapacityFirst
from livepeer_builder.testing import runner

from inference_gateway.adapters.native_request import InvalidNativeRequest, envelope
from inference_gateway.adapters.native_usage import UsageObserver
from inference_gateway.backends.approvals import FixedApprovals
from inference_gateway.backends.discovery import NATIVE, ContractSelection, FilteredDiscovery
from inference_gateway.core.backend import BackendError
from inference_gateway.native import forward

REVISION = "sha256:" + "b" * 64
NATIVE_CHAT = JobRequest(app="chat", model="m", path="/v1/chat/completions", capability=NATIVE)


def admitting(*approvals, now=100):
    return ContractSelection(
        MostCapacityFirst(), contract(), FixedApprovals(approvals, now=lambda: now)
    )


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
        b'{"model":"m","stream":true}',
        b'{"model":"m","x":NaN}',
        b"[]",
        b'{"model":" m"}',
    ],
)
def test_ambiguous_or_unmetered_envelopes_fail(raw):
    with pytest.raises(InvalidNativeRequest):
        request(raw)


def test_explicit_stateless_responses_and_stream_usage():
    body = b'{"model":"m","store":false,"new_field":42}'
    assert envelope(body, path="/v1/responses", request_id="r").body is body
    for extra in [
        {},
        {"store": True},
        {"store": False, "previous_response_id": "x"},
        {"store": False, "background": True},
    ]:
        with pytest.raises(InvalidNativeRequest):
            envelope(
                json.dumps({"model": "m", **extra}).encode(), path="/v1/responses", request_id="r"
            )
    assert request(b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}').streaming
    with pytest.raises(InvalidNativeRequest):
        request(query=b"api_key=secret")
    assert (
        request(headers=[("Connection", "anthropic-beta"), ("Anthropic-Beta", "x")]).headers == ()
    )


def supply():
    meta = runner_envelope(
        "m",
        ("chat_completions",),
        revision=REVISION,
        runner_id="one",  # the only source: Builder Core's runners carry no ID of their own (D63)
        runtime={"name": "vllm", "image": "sha256:" + "a" * 64},
        limits={"context_tokens": 4096},
    )
    # On the orchestrator's origin: Core's discovery reader keeps orchestrator_url only there.
    r = runner(
        "chat",
        "https://orch/apps/one/app",
        orchestrator_url="https://orch",
        metadata=meta,
        capacity_available=1,
    )
    return r, approval("https://orch", "one", "m", revision=REVISION, expires_at=200)


def renamed(candidate, runner_id):
    """The same runner with another ID in its envelope, or with none."""
    meta = json.loads(candidate.metadata)
    meta.pop("runner_id")
    if runner_id is not None:
        meta["runner_id"] = runner_id
    return candidate.model_copy(update={"metadata": json.dumps(meta, separators=(",", ":"))})


def test_selection_requires_external_matching_current_evidence():
    r, granted = supply()
    assert admitting(granted).order([r], NATIVE_CHAT) == [r]
    for change in [
        {"expires_at": 100},
        {"model": "other"},
        {"endpoint": "responses"},
        {"orchestrator": "https://elsewhere"},
        {"revision": "sha256:" + "c" * 64},
        {"runner_id": "two"},
    ]:
        fields = {"orchestrator": "https://orch", "runner_id": "one", "model": "m"}
        fields |= {"revision": REVISION, "expires_at": 200} | change
        with pytest.raises(NoCapacity):
            admitting(approval(**fields)).order([r], NATIVE_CHAT)
    with pytest.raises(NoCapacity):
        admitting().order([r], NATIVE_CHAT)
    for change in [{"metadata": "{}"}, {"capacity_available": 0}, {"capacity_available": None}]:
        with pytest.raises(NoCapacity):
            admitting(granted).order([r.model_copy(update=change)], NATIVE_CHAT)
    with pytest.raises(NoCapacity):
        admitting(granted).order([r], NATIVE_CHAT.model_copy(update={"path": "/admin"}))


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

    def __init__(self, chunks, succeeded=True):
        self.chunks = chunks
        self.verdict = succeeded
        self.closed = self.completed = self.disconnected_count = 0

    def succeeded(self):
        return self.verdict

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


async def test_usage_without_the_entrys_success_is_a_failed_outcome():
    """Measured usage alone isn't success: an error mapping or a broken success rule decides."""
    stream = Stream([CHAT], succeeded=False)
    outcomes = []
    async with forward(
        Backend(stream),
        request(b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}'),
        bind_job=lambda *v: None,
        record_usage=lambda *v: None,
        record_outcome=lambda *v: outcomes.append(v),
    ) as delivery:
        assert b"".join([part async for part in delivery.body]) == CHAT
    assert outcomes == [("r", "failed")] and stream.disconnected_count == 1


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
    import asyncio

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
    import asyncio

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

    right, granted = supply()
    wrong = renamed(right, "wrong").model_copy(
        update={"url": "https://orch/apps/wrong/app", "capacity_available": 100}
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
    policy = admitting(granted)
    async with make_engine(
        runners=[wrong, right],
        decorate=decorate,
        supply=EngineSupply(transport=transport, selection=policy),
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


async def test_the_envelope_s_runner_identity_admits_without_changing_transport():
    original, granted = supply()
    candidate = original.model_copy(update={"url": "https://opaque.proxy.example"})

    class Source:
        async def fetch(self):
            return (candidate,)

    discovered = await FilteredDiscovery(Source(), frozenset({"chat"}), ("https://orch",)).fetch()
    assert discovered == (candidate,)  # discovery hands the runner on as it came
    assert admitting(granted).order(discovered, NATIVE_CHAT) == list(discovered)
    # Metadata is not authorization: the envelope names the runner, an approval admits it.
    with pytest.raises(NoCapacity):
        admitting().order(discovered, NATIVE_CHAT)


@pytest.mark.parametrize("declared", ["other", None])
async def test_a_missing_or_other_identity_never_passes_native_admission(declared):
    original, granted = supply()
    candidate = renamed(original, declared)

    class Source:
        async def fetch(self):
            return (candidate,)

    discovered = await FilteredDiscovery(Source(), frozenset({"chat"}), ("https://orch",)).fetch()
    # Discovery lists it; an ID the approval doesn't name, or no ID, can't match the approval.
    assert discovered == (candidate,)
    with pytest.raises(NoCapacity):
        admitting(granted).order([candidate], NATIVE_CHAT)


def test_identity_is_never_inferred_from_urls():
    candidate, granted = supply()
    missing = renamed(candidate, None)
    assert (
        missing.url == "https://orch/apps/one/app"
    )  # the approved ID is in the URL, not the envelope
    with pytest.raises(NoCapacity):
        admitting(granted).order([missing], NATIVE_CHAT)


def test_the_metadata_limit_is_exactly_1024_bytes():
    candidate, granted = supply()
    meta = json.loads(candidate.metadata)
    raw = json.dumps(meta, separators=(",", ":"))
    meta["attributes"] = {"pad": ""}
    padding = 1024 - len(json.dumps(meta, separators=(",", ":")).encode())
    meta["attributes"]["pad"] = "x" * padding
    fits = json.dumps(meta, separators=(",", ":"))
    assert len(fits.encode()) == 1024 and len(raw.encode()) < 1024
    assert admitting(granted).order([candidate.model_copy(update={"metadata": fits})], NATIVE_CHAT)
    over = fits.replace('"pad":"', '"pad":"x')
    with pytest.raises(NoCapacity):
        admitting(granted).order([candidate.model_copy(update={"metadata": over})], NATIVE_CHAT)


def responses_answer(status, reason=None, streaming=False):
    body = {"status": status, "usage": {"input_tokens": 2, "output_tokens": 1}}
    if reason:
        body["incomplete_details"] = {"reason": reason}
    if streaming:
        return "text/event-stream", sse({"type": "response." + status, "response": body})
    return "application/json", json.dumps(body).encode()


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize(
    "status,reason,success",
    [
        ("completed", None, True),
        ("incomplete", "max_output_tokens", True),
        ("incomplete", "content_filter", True),
        ("failed", None, False),
    ],
)
def test_the_responses_entry_counts_an_incomplete_answer_as_success(
    streaming, status, reason, success
):
    """v2's success rule. The decoder still refuses a cut it can't report as length."""
    content_type, raw = responses_answer(status, reason, streaming)
    reader = contract().reader("responses", status=200, content_type=content_type)
    reader.feed(raw)
    assert reader.finish().success is success


def test_a_chat_stream_cut_before_done_is_not_an_answer():
    reader = contract().reader("chat_completions", status=200, content_type="text/event-stream")
    reader.feed(sse({"choices": [{"index": 0, "finish_reason": "length", "delta": {}}]}))
    assert reader.finish().success is False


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


async def test_a_disconnect_records_the_last_chat_usage():
    import asyncio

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
