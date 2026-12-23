"""What the gateway changes in an SDK message, and nothing else (sdk-alterations.md)."""

import json
import time

import httpx2
import pytest
from anthropic import AsyncAnthropic
from livepeer_builder.testing import Reply
from openai import AsyncOpenAI, BadRequestError
from test_native_http import PATHS, setup

from inference_gateway.adapters.alterations import (
    BACKGROUND,
    STORED_FOLLOW_UP,
    USAGE_REQUIRED,
    Alterations,
    RefusedRequest,
    StreamUsageFilter,
    drop_member,
    set_member,
)
from inference_gateway.adapters.native_request import envelope
from inference_gateway.app import create_app
from inference_gateway.config import Settings
from inference_gateway.runtime import load_livepeer_settings, load_settings
from inference_gateway.testing import FakeBackend

CHAT, RESPONSES = PATHS["chat_completions"], PATHS["responses"]


def sent(body, path=CHAT, **options):
    return envelope(body, path=path, request_id="r", **{"metered": False, **options})


def chunk(**fields):
    return {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m", **fields}


def event(value):
    return b"data: " + (value if isinstance(value, bytes) else json.dumps(value).encode()) + b"\n\n"


def choice(content=None, finish=None):
    return {"index": 0, "delta": {"content": content} if content else {}, "finish_reason": finish}


TOTAL = {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}
TEXT = event(chunk(choices=[choice("hel")])) + event(chunk(choices=[choice("lo", "stop")]))
STREAM = TEXT + event(chunk(choices=[], usage=TOTAL)) + event(b"[DONE]")
UNMETERED = TEXT + event(b"[DONE]")


# --- The request: only the member named changes, and every other byte stays ---


@pytest.mark.parametrize(
    "body,forwarded",
    [
        (
            b'{ "model":"m",\n "stream":true, "t":1.50, "e":"\\u00e9" }',
            b'{"stream_options":{"include_usage":true}, "model":"m",\n'
            b' "stream":true, "t":1.50, "e":"\\u00e9" }',
        ),
        (
            b'{"model":"m","stream":true,"stream_options":null,"z":1}',
            b'{"model":"m","stream":true,"stream_options":{"include_usage":true},"z":1}',
        ),
        (
            b'{"stream_options": { "include_usage" : false, "x":1 },"model":"m","stream":true}',
            b'{"stream_options": { "include_usage" : true, "x":1 },"model":"m","stream":true}',
        ),
        (
            b'{"model":"m","stream":true,"stream_options":{}}',
            b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}',
        ),
        (
            b'{"model":"m","stream":true,"stream_options":{"include_usage":null}}',
            b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}',
        ),
    ],
)
def test_a_stream_without_usage_asks_for_it_and_hides_it(body, forwarded):
    request = sent(body)
    assert request.body == forwarded and request.stream_usage == "hide"


@pytest.mark.parametrize(
    "options,forwarded,shown",
    [
        (None, {"include_usage": True, "continuous_usage_stats": True}, "hide"),
        ({"include_usage": False}, {"include_usage": True, "continuous_usage_stats": True}, "hide"),
        ({"include_usage": True}, {"include_usage": True, "continuous_usage_stats": True}, "final"),
        (
            {"include_usage": True, "continuous_usage_stats": False, "x": 1},
            {"include_usage": True, "continuous_usage_stats": True, "x": 1},
            "final",
        ),
        # The client asked for running totals itself, so it sees them.
        (
            {"include_usage": True, "continuous_usage_stats": True},
            {"include_usage": True, "continuous_usage_stats": True},
            "deliver",
        ),
    ],
)
def test_a_billed_stream_asks_for_running_totals(options, forwarded, shown):
    body = {"model": "m", "stream": True, "t": 1.5}
    if options is not None:
        body["stream_options"] = options
    request = sent(json.dumps(body).encode(), metered=True)
    assert json.loads(request.body) == {**body, "stream_options": forwarded}
    assert request.stream_usage == shown


def test_the_running_usage_flag_leaves_a_stream_that_asks_for_usage_as_sent():
    body = b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}'
    request = sent(body, metered=True, alterations=Alterations(add_running_usage=False))
    assert request.body is body and request.stream_usage == "deliver"


@pytest.mark.parametrize(
    "path,body,forwarded",
    [
        (RESPONSES, b'{"model":"m","input":"hi"}', b'{"store":false,"model":"m","input":"hi"}'),
        (RESPONSES, b'{"model":"m","store":true }', b'{"model":"m","store":false }'),
        (RESPONSES, b'{"model":"m","store":null}', b'{"model":"m","store":false}'),
        (CHAT, b'{"store" : true,"model":"m"}', b'{"store" : false,"model":"m"}'),
        # A nested or escaped look-alike is not the member.
        (
            RESPONSES,
            b'{"model":"m","metadata":{"store":true},"st\\u006fre":true}',
            b'{"model":"m","metadata":{"store":true},"st\\u006fre":false}',
        ),
    ],
)
def test_storage_is_always_off(path, body, forwarded):
    assert sent(body, path).body == forwarded


@pytest.mark.parametrize(
    "path,body",
    [
        (CHAT, b'{"model":"m","future":[1.0]}'),
        (CHAT, b'{"model":"m","store":false}'),
        (CHAT, b'{"model":"m","stream":true,"stream_options":{"include_usage":true}}'),
        (RESPONSES, b'{"model":"m","store":false,"stream":true}'),
        (PATHS["messages"], b'{"model":"m","stream":true,"store":true}'),
    ],
)
def test_anything_else_is_forwarded_as_sent(path, body):
    request = sent(body, path)
    assert request.body is body and request.stream_usage == "deliver"


@pytest.mark.parametrize(
    "field,message",
    [
        ({"previous_response_id": "resp_1"}, STORED_FOLLOW_UP),
        ({"conversation": {"id": "conv_1"}}, STORED_FOLLOW_UP),
        ({"background": True}, BACKGROUND),
    ],
)
@pytest.mark.parametrize("forced", [True, False])
def test_requests_that_need_storage_are_refused_whatever_the_flag(field, message, forced):
    body = json.dumps({"model": "m", "store": False, **field}).encode()
    with pytest.raises(RefusedRequest, match=message[:40]):
        sent(body, RESPONSES, alterations=Alterations(force_store_false=forced))


def test_null_storage_fields_are_the_sdks_defaults():
    body = b'{"model":"m","store":false,"previous_response_id":null,"background":false}'
    assert sent(body, RESPONSES).body is body


# --- The flags ---


def test_the_storage_flag_leaves_the_clients_choice():
    for body in (b'{"model":"m"}', b'{"model":"m","store":true}'):
        assert sent(body, RESPONSES, alterations=Alterations(force_store_false=False)).body is body


def test_the_usage_flag_refuses_an_unbillable_stream_and_allows_it_without_billing():
    body, off = b'{"model":"m","stream":true}', Alterations(add_stream_usage=False)
    with pytest.raises(RefusedRequest, match="billed by token usage"):
        sent(body, alterations=off, metered=True)
    request = sent(body, alterations=off, metered=False)
    assert request.body is body and request.stream_usage == "absent"


def test_the_flags_default_to_the_documented_behaviour():
    assert load_settings({}).alterations == Alterations(True, True)
    assert load_settings({"GATEWAY_ADD_STREAM_USAGE": ""}).alterations.add_stream_usage
    env = {"GATEWAY_ADD_STREAM_USAGE": "false", "GATEWAY_FORCE_STORE_FALSE": "False"}
    assert load_settings(env).alterations == Alterations(False, False)
    off = load_settings({"GATEWAY_ADD_RUNNING_USAGE": "false"})
    assert not off.alterations.add_running_usage
    assert not load_livepeer_settings(off, {}).running_usage
    assert load_livepeer_settings(load_settings({}), {}).running_usage
    with pytest.raises(ValueError, match="GATEWAY_FORCE_STORE_FALSE must be true or false"):
        load_settings({"GATEWAY_FORCE_STORE_FALSE": "off"})


# --- The answer: usage goes, and every other byte stays ---


@pytest.mark.parametrize("size", [1, 2, 7, 10_000])
@pytest.mark.parametrize("ending", [b"\n", b"\r\n", b"\r"])
def test_the_usage_chunk_is_removed_at_every_boundary(size, ending):
    stream, expected = (
        s.replace(b"\n", ending) for s in (b": ping\n\n" + STREAM, b": ping\n\n" + UNMETERED)
    )
    hidden = StreamUsageFilter()
    parts = [hidden.feed(stream[i : i + size]) for i in range(0, len(stream), size)]
    assert b"".join(parts) + hidden.finish() == expected


@pytest.mark.parametrize(
    "before,after",
    [
        (b'{"choices":[{}],"usage":null}', b'{"choices":[{}]}'),
        (b'{"usage": {"a":1}, "choices":[{"t":1.0}]}', b'{"choices":[{"t":1.0}]}'),
        (b'{"a":1 , "usage":null , "choices":[{}]}', b'{"a":1 , "choices":[{}]}'),
        (b'{"choices":[],"usage":null}', b'{"choices":[]}'),
        (b'{"error":{"message":"x"},"usage":{"a":1}}', b'{"error":{"message":"x"}}'),
        (
            b'{"choices":[{"delta":{"content":"usage"}}]}',
            b'{"choices":[{"delta":{"content":"usage"}}]}',
        ),
    ],
)
def test_usage_beside_other_fields_is_cut_out_of_the_event(before, after):
    assert StreamUsageFilter().feed(b"id: 1\n" + event(before)) == b"id: 1\n" + event(after)


def test_an_event_cut_off_at_the_end_is_still_filtered():
    hidden = StreamUsageFilter()
    last = event(chunk(choices=[], usage=TOTAL)).rstrip(b"\n")
    assert hidden.feed(TEXT + last) + hidden.finish() == TEXT


def running(count):
    return {"prompt_tokens": 5, "completion_tokens": count, "total_tokens": 5 + count}


RUNNING = (
    event(chunk(choices=[choice("hel")], usage=running(1)))
    + event(chunk(choices=[choice("lo", "stop")], usage=running(3)))
    + event(chunk(choices=[], usage=TOTAL))
    + event(b"[DONE]")
)


@pytest.mark.parametrize("size", [1, 7, 10_000])
def test_running_totals_go_and_the_total_the_client_asked_for_stays(size):
    def through(stream, **options):
        shown = StreamUsageFilter(**options)
        parts = [shown.feed(stream[i : i + size]) for i in range(0, len(stream), size)]
        return b"".join(parts) + shown.finish()

    assert through(RUNNING, keep_total=True) == STREAM
    assert through(RUNNING) == UNMETERED
    # A runner that ignores the request for running totals.
    assert through(STREAM, keep_total=True) == STREAM
    # One whose only total is on the finishing chunk, with a comment before the end.
    last = event(chunk(choices=[choice("lo", "stop")], usage=TOTAL))
    for end in (event(b"[DONE]"), b": ping\n\n" + event(b"[DONE]"), b""):
        got = through(last + end, keep_total=True)
        assert last in got and len(got) == len(last + end)
    # `usage: null` and an error's usage are the runner's own.
    other = event(chunk(choices=[choice("a")], usage=None)) + event(
        {"error": {"message": "x"}, "usage": TOTAL}
    )
    assert through(other, keep_total=True) == other


def test_several_answers_keep_only_the_final_total():
    first, second = choice("a", "stop"), {**choice("b", "stop"), "index": 1}
    stream = b"".join(event(chunk(choices=[c], usage=running(2))) for c in (first, second))
    end = event(chunk(choices=[], usage=TOTAL)) + event(b"[DONE]")
    cut = b"".join(event(chunk(choices=[c])) for c in (first, second))
    assert StreamUsageFilter(keep_total=True).feed(stream + end) == cut + end


def test_member_edits_keep_the_object_valid():
    assert set_member("{}", "a", "1") == '{"a":1}'
    assert drop_member('{"a":1}', "a") == "{}"
    assert drop_member('{"a":1}', "b") == '{"a":1}'
    assert drop_member('{"a":"},{", "b":2}', "b") == '{"a":"},{"}'


# --- Through the server, with the official SDKs ---


async def call(app, work, secret="local"):
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http:
            async with AsyncOpenAI(
                base_url="http://test/v1", api_key=secret, http_client=http, max_retries=0
            ) as client:
                return await work(client)


def stream_reply(raw=STREAM):
    return Reply(content_type="text/event-stream", chunks=(raw,))


async def chunks_of(client, **options):
    stream = await client.chat.completions.create(
        model="m", messages=[{"role": "user", "content": "hi"}], stream=True, **options
    )
    return [c async for c in stream]


@pytest.mark.parametrize("asked", [None, False, True])
async def test_an_sdk_stream_is_billed_and_shows_usage_only_when_asked(tmp_path, asked):
    app, engine, ledger, secret = setup("chat_completions", stream_reply(RUNNING), tmp_path)
    options = {} if asked is None else {"stream_options": {"include_usage": asked}}
    received = await call(app, lambda client: chunks_of(client, **options), secret)
    assert "".join(c.choices[0].delta.content or "" for c in received if c.choices) == "hello"
    assert [c.usage.completion_tokens for c in received if c.usage] == ([3] if asked else [])
    assert len(received) == (3 if asked else 2)
    body = json.loads(engine.jobs.requests[0][1].raw_body)
    assert body["stream_options"] == {"include_usage": True, "continuous_usage_stats": True}
    (row,) = ledger.rows(ledger.authenticate(secret), 0, time.time() + 1)
    assert (row["input_tokens"], row["output_tokens"], row["outcome"]) == (5, 3, "succeeded")


async def test_with_the_usage_flag_off_billing_decides(tmp_path):
    off = Alterations(add_stream_usage=False)
    app, engine, _, secret = setup("chat_completions", stream_reply(), tmp_path, alterations=off)
    with pytest.raises(BadRequestError) as refused:
        await call(app, chunks_of, secret)
    assert refused.value.body["message"] == USAGE_REQUIRED and not engine.jobs.requests
    app, engine, _, _ = setup("chat_completions", stream_reply(UNMETERED), alterations=off)
    assert len(await call(app, chunks_of)) == 2
    assert "stream_options" not in json.loads(engine.jobs.requests[0][1].raw_body)
    assert not engine.jobs.usage_reports


async def test_an_unmetered_stream_still_needs_its_end():
    off = Alterations(add_stream_usage=False)
    app, _, _, _ = setup("chat_completions", stream_reply(TEXT), alterations=off)
    with pytest.raises(Exception, match="delivery failed|peer closed|Connection"):
        await call(app, chunks_of)


@pytest.mark.parametrize("store", [None, True])
async def test_an_sdk_response_is_never_stored(store):
    answer = {
        "id": "resp_1",
        "object": "response",
        "created_at": 1,
        "status": "completed",
        "model": "m",
        "output": [],
        "store": False,
        "usage": {"input_tokens": 5, "output_tokens": 3, "total_tokens": 8},
    }
    reply = Reply(content_type="application/json", chunks=(json.dumps(answer).encode(),))
    app, engine, _, _ = setup("responses", reply)
    options = {} if store is None else {"store": store}
    result = await call(app, lambda c: c.responses.create(model="m", input="hi", **options))
    assert result.status == "completed"
    assert json.loads(engine.jobs.requests[0][1].raw_body)["store"] is False


async def test_an_sdk_follow_up_on_a_stored_response_is_told_why():
    app, engine, _, _ = setup("responses", Reply())
    with pytest.raises(BadRequestError) as refused:
        await call(
            app, lambda c: c.responses.create(model="m", input="hi", previous_response_id="resp_1")
        )
    assert refused.value.body["message"] == STORED_FOLLOW_UP and not engine.jobs.requests


async def test_a_translated_route_treats_storage_the_same_way():
    app = create_app(FakeBackend(), Settings())
    result = await call(app, lambda c: c.responses.create(model="f", input="hi", store=True))
    assert result.store is False
    message = {"role": "user", "content": "hi"}
    await call(app, lambda c: c.chat.completions.create(model="f", messages=[message], store=True))
    with pytest.raises(BadRequestError) as refused:
        await call(
            app, lambda c: c.responses.create(model="f", input="hi", previous_response_id="r")
        )
    assert refused.value.body["message"] == STORED_FOLLOW_UP


async def test_an_anthropic_stream_is_never_altered():
    usage = {"input_tokens": 5, "output_tokens": 0}
    message = {"id": "m", "type": "message", "role": "assistant", "content": [], "model": "m"}
    raw = b"".join(
        f"event: {value['type']}\ndata: {json.dumps(value)}\n\n".encode()
        for value in (
            {"type": "message_start", "message": {**message, "usage": usage}},
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn"},
                "usage": {"output_tokens": 3},
            },
            {"type": "message_stop"},
        )
    )
    app, engine, _, _ = setup("messages", stream_reply(raw))
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http:
            async with AsyncAnthropic(
                base_url="http://test", api_key="k", http_client=http, max_retries=0
            ) as client:
                async with client.messages.stream(
                    model="m", max_tokens=8, messages=[{"role": "user", "content": "hi"}]
                ) as stream:
                    final = await stream.get_final_message()
    assert final.usage.output_tokens == 3
    assert "stream_options" not in json.loads(engine.jobs.requests[0][1].raw_body)
