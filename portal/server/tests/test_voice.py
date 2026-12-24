"""Live calls from the playground: who may hold one, who pays, and how each way to end it looks."""

import base64
import json
import socket
import threading
import time
from decimal import Decimal
from types import SimpleNamespace

import pytest
from conftest import Office
from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.app import create_app as create_gateway
from inference_gateway.config import Settings as GatewaySettings
from inference_gateway.core.accounting import Price
from inference_gateway.testing import FakeRealtimeBackend
from stand_ins import free_port, serving
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import WebSocketRoute
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect
from websockets.sync.server import serve

from inference_portal.voice import AWAY, MOST_FRAME, PATH

MODEL = "fake-realtime"


@pytest.fixture
def voice(tmp_path, portals):
    """A gateway that sells a voice model, and a customer portal in front of it."""
    path, fake = str(tmp_path / "voice.db"), FakeRealtimeBackend()
    app = create_gateway(
        settings=GatewaySettings(accounting_db=path, admin_port=0), realtime_backend=fake
    )
    ledger = SQLiteLedger(path)
    ledger.set_price(Price.by_minute("v1", MODEL, "usd", Decimal("0.60")))
    operator = ledger.create_user("Operator", "unlimited")
    admin = ledger.create_key(operator, "admin", frozenset({"admin"}))[1]
    key_id, key = ledger.create_key(operator, "portal", frozenset({"portal"}))
    office = Office(ledger=ledger)
    ann = office.customer("Ann")
    with serving(app) as port:

        def portal(**changes):
            private = f"http://127.0.0.1:{app.state.admin_port}"
            public = f"http://127.0.0.1:{port}"
            values = {"gateway_url": private, "gateway_key": key, "gateway_api_url": public}
            return portals("customer", **(values | changes))

        def rows():
            who = ledger.authenticate(admin)
            return ledger.rows(who, 0, 2**33, filters=[("user_id", [ann.id])])

        yield SimpleNamespace(
            fake=fake,
            ann=ann,
            portal=portal,
            rows=rows,
            revoke=lambda: ledger.revoke_key(key_id),
        )


def ring(portal, browser=None, model=MODEL, **options):
    """Opens a socket as the SDK does in this browser."""
    site = portal.settings.public_url
    cookies = "; ".join(f"{c.name}={c.value}" for c in browser.cookies.jar) if browser else ""
    values = {"origin": site, "additional_headers": {"Cookie": cookies}} | options
    protocols = ["realtime", "openai-insecure-api-key.added-by-the-portal"]
    address = f"{site.replace('http', 'ws')}{PATH}?model={model}"
    return connect(address, subprotocols=protocols, proxy=None, **values)


def heard(line, kind):
    """The next event of this kind."""
    while (event := json.loads(line.recv(timeout=5)))["type"] != kind:
        assert event["type"] != "error", event
    return event


def ending(line):
    """What is said last, and how the call ends."""
    last = None
    with pytest.raises(ConnectionClosed):
        while True:
            last = json.loads(line.recv(timeout=5))
    return last, line.close_code, line.close_reason


def when(condition):
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "It didn't happen"
        time.sleep(0.01)


def test_a_customer_talks_and_pays_for_the_time(voice):
    portal = voice.portal()
    with ring(portal, portal.signed_in(voice.ann.email)) as line:
        assert line.subprotocol == "realtime"
        request_id = heard(line, "playground.started")["request_id"]
        assert heard(line, "session.created")["session"]["model"] == MODEL
        item = {"type": "message", "role": "user", "content": [{"text": "good morning"}]}
        line.send(json.dumps({"type": "conversation.item.create", "item": item}))
        line.send(json.dumps({"type": "response.create"}))
        assert heard(line, "response.output_audio_transcript.delta")["delta"].endswith("morning")
        assert base64.b64decode(heard(line, "response.output_audio.delta")["delta"])
        heard(line, "response.done")
    when(lambda: voice.rows() and voice.rows()[0]["outcome"] != "running")
    (row,) = voice.rows()
    assert (row["id"], row["outcome"], row["model"]) == (request_id, "succeeded", MODEL)
    assert Decimal(row["retail_amount"]) == row["seconds"] * Decimal("0.01") > 0
    # Nothing that the browser said about itself went further.
    (session,) = voice.fake.sessions
    assert session.closed and session.request.dialect == "current"


@pytest.mark.parametrize("origin", ["https://evil.example", None])
def test_another_website_cannot_start_a_call(voice, origin):
    portal = voice.portal()
    with pytest.raises(InvalidStatus) as refused:
        ring(portal, portal.signed_in(voice.ann.email), origin=origin)
    assert refused.value.response.status_code == 403
    assert voice.fake.sessions == []


def test_the_staff_portal_has_no_calls(staff):
    with pytest.raises(InvalidStatus):
        ring(staff, staff.signed_in("zoe@example.com"))


def test_a_call_that_cannot_start_says_why(voice):
    portal = voice.portal()
    with ring(portal) as line:
        last, code, _ = ending(line)
    assert (last["type"], last["error"]["message"], code) == ("error", "Sign in first", 1008)
    ann = portal.signed_in(voice.ann.email)
    with ring(portal, ann, "other") as line:
        last, code, _ = ending(line)
    assert last["error"]["message"] == "Model is not available for realtime sessions"
    with ring(portal, ann) as first:
        heard(first, "session.created")
        with ring(portal, ann) as second:
            last, code, _ = ending(second)
    assert last["error"]["message"].startswith("You have 1 realtime session(s) open")
    assert code == 1008 and len(voice.fake.sessions) == 1


@pytest.mark.parametrize(
    ("ends", "seen"),
    [
        ({"code": 4001}, (4001, "")),
        ({"code": 1000}, (1000, "")),
        ({"lost": True}, (1011, "session_lost")),
    ],
)
def test_the_page_sees_how_the_gateway_ended_the_call(voice, ends, seen):
    portal = voice.portal()
    with ring(portal, portal.signed_in(voice.ann.email)) as line:
        heard(line, "session.created")
        voice.fake.sessions[0].hang_up(**ends)
        assert ending(line)[1:] == seen


def test_a_gateway_that_vanishes_ends_the_call(voice):
    with serve(lambda line: line.socket.shutdown(socket.SHUT_RDWR), "127.0.0.1", 0) as gone:
        threading.Thread(target=gone.serve_forever, daemon=True).start()
        port = gone.socket.getsockname()[1]
        portal = voice.portal(gateway_api_url=f"http://127.0.0.1:{port}")
        with ring(portal, portal.signed_in(voice.ann.email)) as line:
            assert ending(line)[1] == 1011


@pytest.mark.parametrize("politely", [True, False])
def test_leaving_the_page_ends_the_call(voice, politely):
    portal = voice.portal()
    with ring(portal, portal.signed_in(voice.ann.email)) as line:
        heard(line, "session.created")
        if not politely:
            line.socket.shutdown(socket.SHUT_RDWR)
    when(lambda: voice.fake.sessions[0].closed)
    when(lambda: voice.rows()[0]["outcome"] == "succeeded")


def test_leaving_before_the_call_is_set_up_gives_it_up(voice):
    with socket.create_server(("127.0.0.1", 0)) as silent:
        silent.settimeout(5)
        port = silent.getsockname()[1]
        portal = voice.portal(gateway_api_url=f"http://127.0.0.1:{port}")
        with ring(portal, portal.signed_in(voice.ann.email)):
            asked, _ = silent.accept()
            asked.settimeout(5)
            assert b"X-Gateway-Customer: " + voice.ann.id.encode() in asked.recv(4096)
        with asked:
            assert asked.recv(1) == b""  # The portal hung up.


def test_what_is_no_event_ends_the_call(voice):
    portal = voice.portal()
    ann = portal.signed_in(voice.ann.email)
    for frame, code in ((b"sound", 1003), ("x" * (MOST_FRAME + 1), 1009)):
        with ring(portal, ann) as line:
            heard(line, "session.created")
            line.send(frame)
            assert ending(line)[1] == code
        when(lambda: voice.fake.open_sessions == 0)
    assert all(session.received == [] for session in voice.fake.sessions)


def test_a_gateway_that_is_down_or_refuses_the_portal_is_said_as_that(voice, caplog):
    caplog.set_level("INFO", "inference_portal")

    def told(portal, browser):
        caplog.clear()
        with ring(portal, browser) as line:
            last, code, _ = ending(line)
        assert (last["error"]["message"], code) == (AWAY, 1008)
        (said,) = [json.loads(record.message) for record in caplog.records]
        assert said["event"] == "gateway_unreachable"
        return said["reason"]

    down = voice.portal(gateway_api_url=f"http://127.0.0.1:{free_port()}")
    assert told(down, down.signed_in(voice.ann.email)) == "ConnectionRefusedError"

    async def refuse(line):  # It is the portal's key, so a customer can do nothing about it.
        error = {"error": {"message": "The API key is wrong"}}
        await line.send_denial_response(JSONResponse(error, 401))

    with serving(Starlette(routes=[WebSocketRoute("/v1/realtime", refuse)])) as port:
        closed = voice.portal(gateway_api_url=f"http://127.0.0.1:{port}")
        browser = closed.signed_in(voice.ann.email)
        assert told(closed, browser) == "voice refused with 401"
    voice.revoke()
    assert told(closed, browser) == "key refused with 401"
