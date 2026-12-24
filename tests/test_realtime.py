"""Realtime sessions over a real socket, with the OpenAI SDK (docs/product-specs/realtime.md)."""

import asyncio
import base64
import json
import socket
import time
from contextlib import asynccontextmanager
from decimal import Decimal

import httpx2
import pytest
import uvicorn
import websockets
from livepeer_builder import JobRequest
from livepeer_builder.services.discovery import MostCapacityFirst
from livepeer_builder.testing import FakeEngine, ScriptedReply, ScriptedSocket, runner
from openai import AsyncOpenAI

from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.app import create_app
from inference_gateway.backends.discovery import ProtocolSelection
from inference_gateway.backends.realtime_livepeer import LivepeerRealtimeBackend
from inference_gateway.config import LivepeerSettings, ModelRoute, RealtimeOptions, Settings
from inference_gateway.core.accounting import Price
from inference_gateway.core.backend import BackendError, BackendUnavailable
from inference_gateway.core.realtime import RealtimeRequest
from inference_gateway.testing import FakeRealtimeBackend

MODEL = "fake-realtime"


@asynccontextmanager
async def serve(app):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    config = uvicorn.Config(app, log_level="error", lifespan="on", timeout_graceful_shutdown=2)
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(5):
            while not server.started:
                if task.done():
                    await task
                await asyncio.sleep(0.01)
        yield f"127.0.0.1:{sock.getsockname()[1]}", server
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 10)
        sock.close()


class Book:
    def __init__(self, tmp_path, *, model=MODEL):
        self.ledger = SQLiteLedger(str(tmp_path / "retail.db"))
        self.ledger.set_price(Price.by_minute("v1", model, "usd", Decimal("0.60")))
        self.alice, self.bob = self.key("Alice"), self.key("Bob")

    def key(self, name, scopes=("inference", "reports")):
        user = self.ledger.create_user(name, "unlimited")
        return self.ledger.create_key(user, "test", frozenset(scopes))[1]

    @property
    def rows(self):
        admin = self.ledger.authenticate(self.key("Operator", ("admin",)))
        return self.ledger.rows(admin, 0, time.time() + 1)


def gateway(backend, book=None, **settings):
    db = book.ledger.path if book else None
    return create_app(settings=Settings(accounting_db=db, **settings), realtime_backend=backend)


def connect(host, key="local", model=MODEL, **options):
    headers = {"Authorization": "Bearer " + key, **options.pop("headers", {})}
    query = options.pop("query", f"model={model}")
    return websockets.connect(
        f"ws://{host}/v1/realtime?{query}", additional_headers=headers, **options
    )


def named(user):
    return {"X-Gateway-Customer": user}


async def when(condition):
    async with asyncio.timeout(10):
        while not condition():  # noqa: ASYNC110 - it polls a thread's work, or the fake's lists
            await asyncio.sleep(0.01)


async def settled(book, count=1):
    await when(
        lambda: len(book.rows) >= count and all(r["outcome"] != "running" for r in book.rows)
    )
    return book.rows


async def refusal(host, **options):
    with pytest.raises(websockets.InvalidStatus) as refused:
        async with connect(host, **options):
            pass
    response = refused.value.response
    return response.status_code, json.loads(response.body)["error"], response.headers


# --- The SDK, in both dialects ---


@pytest.mark.parametrize("dialect", ["current", "beta"])
async def test_the_sdk_holds_a_conversation_and_its_time_is_charged(tmp_path, dialect):
    book, backend = Book(tmp_path), FakeRealtimeBackend()
    audio = "response.audio" if dialect == "beta" else "response.output_audio"
    tool = {"type": "function", "name": "weather", "parameters": {"type": "object"}}
    async with serve(gateway(backend, book)) as (host, _):
        async with AsyncOpenAI(
            api_key=book.alice,
            base_url=f"http://{host}/v1",
            websocket_base_url=f"ws://{host}/v1",
        ) as client:
            realtime = client.beta.realtime if dialect == "beta" else client.realtime
            async with realtime.connect(model=MODEL) as connection:

                async def until(kind):
                    events = [await asyncio.wait_for(connection.recv(), 5)]
                    while events[-1].type not in {kind, "error"}:
                        events.append(await asyncio.wait_for(connection.recv(), 5))
                    return events

                async def say(text):
                    content = [{"type": "input_text", "text": text}]
                    item = {"type": "message", "role": "user", "content": content}
                    await connection.conversation.item.create(item=item)
                    await connection.response.create()
                    return await until("response.done")

                assert (await until("session.created"))[0].session.model == MODEL
                session = {"tools": [tool]} if dialect == "beta" else {"type": "realtime"}
                await connection.session.update(session={**session, "tools": [tool]})
                assert (await until("session.updated"))[-1].type == "session.updated"

                events = await say("hello")
                words = [e.delta for e in events if e.type == audio + "_transcript.delta"]
                assert words == ["Echo: hello"] and any(e.type == audio + ".delta" for e in events)

                call = next(
                    e for e in await say("use weather") if e.type.endswith("arguments.done")
                )
                assert json.loads(call.arguments) == {"city": "Boston"}
                output = {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": "sunny",
                }
                await connection.conversation.item.create(item=output)
                await connection.response.create()
                events = await until("response.done")
                assert any(getattr(e, "delta", "") == "Echo: sunny" for e in events)

                for sound in (b"\x01" * 480, bytes(480)):
                    encoded = base64.b64encode(sound).decode()
                    await connection.input_audio_buffer.append(audio=encoded)
                kinds = [e.type for e in await until("response.done")]
                assert "input_audio_buffer.speech_started" in kinds
                assert "conversation.item.input_audio_transcription.completed" in kinds

                await connection.send({"type": "nonsense"})
                assert (await until("error"))[-1].type == "error"
        (row,) = await settled(book)
    (held,) = backend.sessions
    assert held.request.dialect == dialect and held.closed
    assert (row["outcome"], row["protocol"], row["billing_status"]) == (
        "succeeded",
        "realtime",
        "charged",
    )
    assert row["seconds"] >= 1 and Decimal(row["retail_amount"]) == row["seconds"] * Decimal("0.01")
    assert row["input_tokens"] == len("hello" + "use weather" * 2 + "speech")
    assert row["output_tokens"] == 20 and row["job_id"] == held.job_id


# --- The relay ---


async def test_frames_pass_as_they_are_in_order_both_ways():
    backend = FakeRealtimeBackend()
    sent = ['{"type": "response.cancel", "n": 1.50, "e": "\\u00e9"}', b"\x00\xff", "not json", "é"]
    async with serve(gateway(backend)) as (host, _):
        async with connect(host) as client:
            await client.recv()
            for frame in sent:
                await client.send(frame)
            await when(lambda: len(backend.sessions[0].received) == len(sent))
            assert backend.sessions[0].received == sent
            await when(backend.sessions[0]._out.empty)
            pushed = ['{ "type":"x" , "n":1.0 }', b"\x01\x02", '{"type":"response.done"}']
            for frame in pushed:
                backend.sessions[0].push(frame)
            got = [await client.recv()]
            while got[-1] != pushed[-1]:
                got.append(await asyncio.wait_for(client.recv(), 5))
            assert got[-3:] == pushed


async def test_a_large_frame_passes():
    backend = FakeRealtimeBackend()
    async with serve(gateway(backend)) as (host, _):
        async with connect(host, max_size=None) as client:
            frame = json.dumps({"type": "response.cancel", "x": "a" * 15 * 1024 * 1024})
            await client.send(frame)
            backend.sessions[0].push("end")
            while await asyncio.wait_for(client.recv(), 10) != "end":
                pass
            await when(lambda: backend.sessions[0].received)
    assert backend.sessions[0].received == [frame]


@pytest.mark.parametrize("holder", ["session", "response"])
@pytest.mark.parametrize("spelling", ["plain", "escaped", "binary"])
async def test_mcp_tools_are_held_back_unless_the_route_allows_them(holder, spelling):
    kind = {"session": "session.update", "response": "response.create"}[holder]
    tool = {"type": "mcp", "server_url": "https://mcp.example", "authorization": "customer-secret"}
    event = json.dumps({"type": kind, "event_id": "mine", holder: {"tools": [tool]}})
    if spelling == "escaped":
        event = event.replace("mcp", "\\u006dcp")
    event = event.encode() if spelling == "binary" else event
    harmless = json.dumps({"type": "response.cancel", "note": "mcp \u00e9"})
    for allowed in (False, True):
        backend = FakeRealtimeBackend(allow_mcp=allowed)
        async with serve(gateway(backend)) as (host, _):
            async with connect(host) as client:
                await client.recv()
                await client.send(event)
                answer = json.loads(await asyncio.wait_for(client.recv(), 5))
                await client.send(harmless)
                received = backend.sessions[0].received
                await when(lambda received=received: harmless in received)
        assert (event in backend.sessions[0].received) is allowed
        if not allowed:
            assert answer["error"]["code"] == "mcp_not_allowed"
            assert answer["error"]["event_id"] == "mine"


# --- Who may start, and when not ---


async def test_a_session_that_cannot_start_is_an_http_error_with_a_reason(tmp_path):
    book = Book(tmp_path)
    reports_only = book.key("Reader", ("reports",))
    backend = FakeRealtimeBackend(dialects=frozenset({"current"}))
    async with serve(gateway(backend, book)) as (host, _):
        assert (await refusal(host, key="wrong"))[0] == 401
        assert (await refusal(host, key=reports_only))[0] == 403
        key = book.alice
        for options, words in (
            ({"query": ""}, "Name a model"),
            ({"model": "fake-model"}, "not available for realtime"),
            ({"query": f"model={MODEL}&intent=transcription"}, "transcription"),
            ({"query": f"model={MODEL}&call_id=rtc_1"}, "joining a call"),
            ({"headers": {"OpenAI-Beta": "realtime=v1"}}, "doesn't speak the beta"),
        ):
            status, error, _ = await refusal(host, key=key, **options)
            assert status == 400 and words in error["message"], error
        book.ledger.set_price(Price("tokens", MODEL, "usd", Decimal(1), Decimal(1)))
        status, error, _ = await refusal(host, key=key)
        assert status == 400 and "no configured retail price" in error["message"]
    assert not backend.sessions and not book.rows


async def test_one_session_for_each_customer_and_a_total_for_all(tmp_path):
    book, backend = Book(tmp_path), FakeRealtimeBackend()
    carol = book.key("Carol")
    async with serve(gateway(backend, book, realtime_max_sessions=2)) as (host, _):
        async with connect(host, key=book.alice):
            status, error, headers = await refusal(host, key=book.alice)
            assert status == 429 and "1 realtime session(s) open" in error["message"]
            assert (error["type"], error["code"]) == ("rate_limit_error", "rate_limit_exceeded")
            async with connect(host, key=book.bob):
                status, error, headers = await refusal(host, key=carol)
                assert status == 503 and headers["retry-after"] == "30"
        await settled(book, 2)
        async with connect(host, key=book.alice):  # Her first has ended.
            pass
        rows = await settled(book, 3)
    assert len(rows) == 3 and backend.open_sessions == 0


async def test_the_portal_opens_a_session_for_each_customer(tmp_path):
    book, backend = Book(tmp_path), FakeRealtimeBackend()
    users = [book.ledger.authenticate(key).user_id for key in (book.alice, book.bob)]
    alice, bob = ({"key": book.key("Portal", ("portal",)), "headers": h} for h in map(named, users))
    async with serve(gateway(backend, book)) as (host, _):
        async with connect(host, **alice):
            assert (await refusal(host, **alice))[0] == 429  # Counted as hers, not as the key's.
            async with connect(host, **bob):
                pass
        await settled(book, 2)
        assert (await refusal(host, key=book.alice, headers=named(users[0])))[0] == 403
        assert (await refusal(host, key=alice["key"]))[0] == 403
    assert {row["user_id"] for row in book.rows} == set(users)


async def test_a_shared_key_has_only_the_total():
    backend = FakeRealtimeBackend()
    async with serve(gateway(backend, api_key="shared")) as (host, _):
        assert (await refusal(host, key="wrong"))[0] == 401
        async with connect(host, key="shared"), connect(host, key="shared"):
            assert backend.open_sessions == 2


@pytest.mark.parametrize(
    "error,status,code",
    [
        (BackendUnavailable("busy"), 503, "api_error"),
        (BackendError("private detail"), 502, "api_error"),
    ],
)
async def test_a_runner_that_does_not_start_costs_nothing(tmp_path, error, status, code):
    class Broken(FakeRealtimeBackend):
        async def open(self, request):
            raise error

    book = Book(tmp_path)
    async with serve(gateway(Broken(), book)) as (host, _):
        got, body, headers = await refusal(host, key=book.alice)
        (row,) = await settled(book)
    assert got == status and body["code"] == code and "private" not in body["message"]
    assert ("retry-after" in headers) is (status == 503)
    assert (row["outcome"], row["seconds"], row["retail_amount"]) == ("failed", None, None)


# --- How a session ends ---


@pytest.mark.parametrize(
    "ending,code,outcome",
    [
        ({"code": 1000}, 1000, "succeeded"),
        ({"code": 4001}, 4001, "succeeded"),
        ({"code": 1005}, 1000, "succeeded"),  # A close frame without a code.
        ({"code": 1006}, 1011, "failed"),  # No close frame: the connection dropped.
        ({"code": None, "lost": True}, 1011, "failed"),
    ],
)
async def test_the_client_learns_how_the_runner_ended(tmp_path, ending, code, outcome):
    book, backend = Book(tmp_path), FakeRealtimeBackend()
    async with serve(gateway(backend, book)) as (host, _):
        async with connect(host, key=book.alice) as client:
            await client.recv()
            backend.sessions[0].hang_up(**ending)
            await asyncio.wait_for(client.wait_closed(), 5)
            assert client.close_code == code
        (row,) = await settled(book)
    assert row["outcome"] == outcome and row["seconds"] == 1 and backend.sessions[0].closed


async def test_the_longest_time_ends_a_session(tmp_path):
    book, backend = Book(tmp_path), FakeRealtimeBackend(max_seconds=1)
    async with serve(gateway(backend, book)) as (host, _):
        async with connect(host, key=book.alice) as client:
            await asyncio.wait_for(client.wait_closed(), 5)
            assert (client.close_code, client.close_reason) == (1008, "session_expired")
        (row,) = await settled(book)
    assert row["outcome"] == "succeeded" and row["seconds"] == 1 and backend.sessions[0].closed


async def test_a_runner_that_stops_reading_ends_the_session(tmp_path, monkeypatch):
    monkeypatch.setattr("inference_gateway.adapters.realtime_socket.SEND_SECONDS", 0.3)
    for leaves in (False, True):
        (folder := tmp_path / str(leaves)).mkdir()
        book, backend = Book(folder), FakeRealtimeBackend()
        async with serve(gateway(backend, book)) as (host, _):
            async with connect(host, key=book.alice) as client:
                await client.recv()
                backend.sessions[0].reading.clear()
                await client.send('{"type": "response.cancel"}')
                if not leaves:
                    await asyncio.wait_for(client.wait_closed(), 5)
                    assert (client.close_code, client.close_reason) == (1011, "session_lost")
            (row,) = await settled(book)
            assert row["seconds"] == 1 and backend.sessions[0].closed
            assert row["outcome"] in ({"failed", "disconnected"} if leaves else {"failed"})
            async with connect(host, key=book.alice) as client:  # The slot is free again.
                await client.recv()


@pytest.mark.parametrize("count", [10**20, 1_000_000_001])
async def test_a_senseless_token_count_does_not_lose_the_charge(tmp_path, count):
    book, backend = Book(tmp_path), FakeRealtimeBackend()
    async with serve(gateway(backend, book)) as (host, _):
        async with connect(host, key=book.alice) as client:
            await client.recv()
            for tokens in (7, count):
                usage = {"input_tokens": tokens, "output_tokens": 1}
                done = {"type": "response.done", "response": {"usage": usage}}
                backend.sessions[0].push(json.dumps(done))
                await client.recv()
        (row,) = await settled(book)
    assert (row["billing_status"], row["seconds"], row["input_tokens"]) == ("charged", 1, 7)


async def test_a_client_that_vanishes_is_charged_and_frees_the_runner(tmp_path):
    book, backend = Book(tmp_path), FakeRealtimeBackend()
    async with serve(gateway(backend, book)) as (host, _):
        client = await connect(host, key=book.alice)
        await client.recv()
        client.transport.abort()
        (row,) = await settled(book)
    assert row["outcome"] == "disconnected" and row["seconds"] == 1 and backend.sessions[0].closed


async def test_a_stop_closes_both_sides_and_charges(tmp_path):
    book, backend = Book(tmp_path), FakeRealtimeBackend()
    async with serve(gateway(backend, book)) as (host, server):
        client = await connect(host, key=book.alice)
        await client.recv()
        server.should_exit = True
        await asyncio.wait_for(client.wait_closed(), 5)
        assert client.close_code == 1012
    (row,) = book.rows
    assert row["outcome"] == "disconnected" and row["seconds"] == 1 and backend.sessions[0].closed


def test_a_crash_charges_nothing(tmp_path):
    book = Book(tmp_path)
    principal = book.ledger.authenticate(book.alice)
    book.ledger.begin("req_1", principal, MODEL, "fake", "realtime", "minute")
    book.ledger.recover()
    (row,) = book.rows
    assert (row["outcome"], row["retail_amount"]) == ("interrupted", None)


def test_a_charged_session_stays_charged_when_the_network_charged_nothing(tmp_path):
    from inference_gateway.core.accounting import Observation

    book = Book(tmp_path)
    principal = book.ledger.authenticate(book.alice)
    book.ledger.begin("req_1", principal, MODEL, "fake", "realtime", "minute")
    book.ledger.record_session("req_1", 60, None)
    book.ledger.record_session("req_1", 60, None)
    with pytest.raises(ValueError, match="Conflicting duration"):
        book.ledger.record_session("req_1", 61, None)
    book.ledger.outcome("req_1", "succeeded")
    book.ledger.observation("req_1", Observation("none"))
    (row,) = book.rows
    assert (row["billing_status"], row["retail_amount"]) == ("charged", "0.600000000")


# --- On Builder Core's sessions ---

APP = "live/voice-agent"
SECRET = {
    "style": "client_secret",
    "path": "/realtime",
    "secret_paths": {"current": "/realtime/client_secrets", "beta": "/session"},
}


def livepeer(connect, *runners):
    voice = runner(
        APP, metadata="its own format", orchestrator_url="https://orch", capacity_available=1
    ).model_copy(update={"mode": "persistent"})
    engine = FakeEngine(streaming=True, runners=list(runners) or [voice])
    options = RealtimeOptions.model_validate({"connect": connect, "keepalive_path": "/healthz"})
    route = ModelRoute(name="voice", app=APP, mode="realtime", realtime=options)
    settings = LivepeerSettings(routes=(route,), approved_orchestrators=("https://orch",))
    return engine, LivepeerRealtimeBackend(engine, settings)


def answers(engine, *replies):
    engine.sessions.replies[APP] = [
        ScriptedReply(status_code=status, parts=(json.dumps(body).encode(),))
        for status, body in replies
    ]


def still_open(engine):
    return [s for s in engine.sessions._sessions.values() if s.state == "open"]


@pytest.mark.parametrize(
    "dialect,path,answer",
    [
        ("current", "/realtime/client_secrets", {"value": "ek_1"}),
        ("beta", "/session", {"client_secret": {"value": "ek_1"}}),
    ],
)
async def test_a_client_secret_is_asked_for_in_the_dialect_and_kept_here(dialect, path, answer):
    engine, backend = livepeer(SECRET)
    answers(engine, (200, answer))
    socket = ScriptedSocket(greeting=("hello",))
    engine.sessions.sockets[APP] = [socket]
    assert backend.models() == ("voice",) and backend.dialects("voice") == {"current", "beta"}
    session = await backend.open(RealtimeRequest("req_1", "voice", dialect))
    ((_, asked),) = engine.sessions.forwarded
    ((_, opened),) = engine.sessions.connected
    assert (asked.method, asked.path) == ("POST", path)
    assert opened.request.path == "/realtime" and opened.request.query == "model=voice"
    assert dict(opened.request.headers) == {
        "sec-websocket-protocol": "realtime, openai-insecure-api-key.ek_1"
    }
    (held,) = still_open(engine)
    assert (held.max_duration_s, held.keepalive_path, held.relay) == (3630, "/healthz", "verbatim")
    assert await session.receive() == "hello"
    socket.close_from_app(4002)
    assert await session.receive() is None
    assert session.close_code == 4002 and not session.lost
    await session.aclose()
    assert not still_open(engine)


async def test_a_direct_runner_is_told_the_dialect_by_header():
    engine, backend = livepeer({"path": "/v1/realtime", "dialects": ["current", "beta"]})
    for dialect, headers in (("current", {}), ("beta", {"openai-beta": "realtime=v1"})):
        session = await backend.open(RealtimeRequest("req_" + dialect, "voice", dialect))
        _, opened = engine.sessions.connected[-1]
        assert opened.request.path == "/v1/realtime" and dict(opened.request.headers) == headers
        await session.aclose()
    assert not engine.sessions.forwarded


@pytest.mark.parametrize(
    "status,body,error",
    [
        (503, {}, BackendUnavailable),
        (500, {"value": "ek"}, BackendError),
        (200, {}, BackendError),
        (200, {"value": "two, protocols"}, BackendError),
        (200, {"value": "line\r\nbreak"}, BackendError),
        (200, {"value": 1}, BackendError),
        (200, {"value": "x" * 300_000}, BackendError),
    ],
)
async def test_a_failed_setup_leaves_no_session_open(status, body, error):
    engine, backend = livepeer(SECRET)
    answers(engine, (status, body))
    with pytest.raises(error):
        await backend.open(RealtimeRequest("req_1", "voice", "current"))
    assert engine.sessions._sessions and not still_open(engine)


@pytest.mark.parametrize("silent", ["forward", "connect"])
async def test_a_runner_that_goes_silent_in_setup_is_given_up(monkeypatch, silent):
    monkeypatch.setattr("inference_gateway.backends.realtime_livepeer.SETUP_SECONDS", 0.1)
    engine, backend = livepeer(SECRET)
    answers(engine, (200, {"value": "ek_1"}))

    async def never(*_):
        await asyncio.Event().wait()

    monkeypatch.setattr(engine.sessions, silent, never)
    with pytest.raises(BackendError, match="could not be reached"):
        async with asyncio.timeout(5):
            await backend.open(RealtimeRequest("req_1", "voice", "current"))
    assert engine.sessions._sessions and not still_open(engine)


def two_apps(*free):
    """One model from two apps that differ in everything a route can say; `free` have a runner."""
    first = {"connect": {"path": "/one"}, "max_session_seconds": 60}
    second = {"connect": {"path": "/two", "dialects": ["current", "beta"]}, "allow_mcp": True}
    routes = tuple(
        ModelRoute(
            name="voice",
            app=app,
            mode="realtime",
            realtime=RealtimeOptions.model_validate(options),
        )
        for app, options in (("team/one", first), ("team/two", second))
    )
    runners = [
        runner(app, orchestrator_url="https://orch", capacity_available=int(app in free))
        for app in ("team/one", "team/two")
    ]
    runners = [r.model_copy(update={"mode": "persistent"}) for r in runners]
    engine = FakeEngine(streaming=True, runners=runners)
    return engine, LivepeerRealtimeBackend(engine, LivepeerSettings(routes=routes))


@pytest.mark.parametrize(
    "free,dialect,path,limit,mcp",
    [
        (("team/one", "team/two"), "current", "/one", 60, False),
        (("team/two",), "current", "/two", 3600, True),
        (("team/one", "team/two"), "beta", "/two", 3600, True),
        ((), "current", "/one", 60, False),
    ],
    ids=["first", "first-is-busy", "first-lacks-the-dialect", "none-free"],
)
async def test_a_model_sold_from_two_apps_uses_one_that_can_serve(free, dialect, path, limit, mcp):
    engine, backend = two_apps(*free)
    assert backend.models() == (("voice",) if free else ())
    assert backend.dialects("voice") == {"current", "beta"}
    if not free:
        # The engine is still asked, and says why; discovery may be behind.
        assert backend._route(RealtimeRequest("r", "voice", dialect)).app == "team/one"
        return
    session = await backend.open(RealtimeRequest("req_1", "voice", dialect))
    ((_, opened),) = engine.sessions.connected
    assert opened.request.path == path
    (held,) = still_open(engine)
    assert held.max_duration_s == limit + 30
    assert (session.max_seconds, session.allows_mcp) == (limit, mcp)
    await session.aclose()


@pytest.mark.parametrize(
    "change",
    [
        {"mode": "single-shot"},
        {"capacity_available": 0},
        {"orchestrator_url": "https://elsewhere"},
    ],
)
def test_only_a_free_persistent_runner_of_an_approved_orchestrator_is_listed(change):
    voice = runner(APP, orchestrator_url="https://orch", capacity_available=1)
    offered = voice.model_copy(update={"mode": "persistent", **change})
    _, backend = livepeer(SECRET, offered)
    assert backend.models() == ()


async def test_a_session_lost_by_the_network_is_told_apart():
    engine, backend = livepeer({})
    session = await backend.open(RealtimeRequest("req_1", "voice", "current"))
    (held,) = still_open(engine)
    engine.sessions.end(held.id, "funding_stopped")
    assert session.lost
    await session.aclose()


# --- Listing and selection ---


async def listed(app, key="local", **headers):
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as http:
        answer = await http.get("/v1/models", headers={"authorization": "Bearer " + key, **headers})
    return [model.get("id") or model["name"] for model in answer.json().get("data", [])]


async def test_a_realtime_model_is_listed_for_openai_while_a_runner_is_free(tmp_path):
    backend, anthropic = FakeRealtimeBackend(), {"anthropic-version": "2023-06-01"}
    assert MODEL in await listed(gateway(backend))
    assert MODEL not in await listed(gateway(backend), **anthropic)
    assert MODEL not in await listed(gateway(FakeRealtimeBackend(capacity=0)))
    book = Book(tmp_path)
    assert await listed(gateway(backend, book), book.alice) == [MODEL]
    book.ledger.set_price(Price("tokens", MODEL, "usd", Decimal(1), Decimal(1)))
    assert await listed(gateway(backend, book), book.alice) == []


def test_a_sessions_job_is_ranked_without_a_model_or_path():
    class Never:
        def order(self, candidates, request):
            raise AssertionError("not a session's policy")

    voice = runner(APP)
    policy = ProtocolSelection(Never(), Never(), MostCapacityFirst())
    assert policy.order([voice], JobRequest(app=APP, mode="session")) == [voice]
