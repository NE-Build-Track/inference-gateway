"""The playground's calls: a signed-in customer makes them, and nobody else can be made to pay."""

import asyncio
import contextlib
import threading
from contextlib import contextmanager

import httpx2
import pytest
from inference_gateway.app import create_app as create_gateway
from inference_gateway.config import Settings as GatewaySettings
from stand_ins import serving
from starlette.applications import Starlette
from starlette.responses import StreamingResponse
from starlette.routing import Route

from inference_portal.playground import CALLS, MOST_BODY, ROOT, PassedOn

CHAT = {"model": "fake-model", "messages": [{"role": "user", "content": "hi"}]}
ANTHROPIC = {"anthropic-version": "2023-06-01"}


def rows(office, customer):
    who = office.ledger.authenticate(office.keys["admin"])
    return office.ledger.rows(who, 0, 2**33, filters=[("user_id", [customer.id])])


def test_every_call_is_one_the_gateway_has(tmp_path):
    settings = GatewaySettings(accounting_db=str(tmp_path / "gateway.db"))
    has = {
        (method, route.path)
        for route in create_gateway(settings=settings).routes
        for method in getattr(route, "methods", None) or ()
    }
    assert set(CALLS) <= has


@pytest.mark.parametrize(
    ("path", "body", "headers"),
    [
        ("/v1/chat/completions", CHAT, {}),
        ("/v1/responses", {"model": "fake-model", "input": "hi"}, {}),
        ("/v1/messages", CHAT | {"max_tokens": 99}, ANTHROPIC),
    ],
)
def test_a_customer_pays_for_what_they_try(customers, office, path, body, headers):
    answer = customers.signed_in(office.ann.email).post(ROOT + path, json=body, headers=headers)
    assert answer.status_code == 200 and "Echo: hi" in answer.text
    assert answer.headers["cache-control"] == "no-store"
    (row,) = rows(office, office.ann)
    assert row["id"] == answer.headers["x-request-id"] and row["retail_amount"] != "0"
    assert row["key_id"] == office.ledger.authenticate(office.keys["portal"]).key_id


def test_each_sdk_is_told_its_own_models(customers, office):
    browser = customers.signed_in(office.ann.email)
    (openai,) = browser.get(ROOT + "/v1/models").json()["data"]
    assert (openai["id"], openai["object"]) == ("fake-model", "model")
    (anthropic,) = browser.get(ROOT + "/v1/models", headers=ANTHROPIC).json()["data"]
    assert (anthropic["id"], anthropic["type"]) == ("fake-model", "model")
    typesafe = browser.get(ROOT + "/v1/models", headers={"x-typesafe-sdk": "js"})
    assert typesafe.status_code == 200 and "fake-model" not in typesafe.text
    assert browser.get(ROOT + "/v1/models/fake-model").json() == openai
    assert browser.get(ROOT + "/v1/models/some%2Fother").status_code == 404
    listed = browser.get(ROOT + "/models").json()["data"]
    assert listed == [
        {"model": "fake-model", "endpoints": ["chat_completions", "messages", "responses"]}
    ]


def test_the_gateways_own_refusal_reaches_the_page(customers, office):
    browser = customers.signed_in(office.ann.email)
    refused = browser.post(ROOT + "/v1/embeddings", json={"model": "fake-model", "input": "hi"})
    assert refused.status_code == 400 and refused.headers["x-should-retry"] == "false"
    message = "Model is not available on this endpoint"
    assert refused.json()["error"]["message"] == message
    assert rows(office, office.ann) == []


def test_files_are_passed_on_as_they_were_sent(customers, office):
    browser = customers.signed_in(office.ann.email)
    sent = {"data": {"model": "fake-model"}, "files": {"image": ("a.png", b"\x89PNG\r\n\0")}}
    # The gateway could read the form, because it knows which model is asked for.
    refused = browser.post(ROOT + "/v1/images/variations", **sent)
    assert refused.json()["error"]["message"] == "Model is not available on this endpoint"
    sent["data"] = {}
    refused = browser.post(ROOT + "/v1/images/variations", **sent)
    assert "one model" in refused.json()["error"]["message"]


def test_nobody_else_can_be_made_to_pay(customers, office):
    path = ROOT + "/v1/chat/completions"
    browser = customers.signed_in(office.ann.email)
    claims = {"X-Gateway-Customer": office.bob.id, "Authorization": f"Bearer {office.bob.secret}"}
    claims |= {"x-api-key": office.bob.secret}
    assert browser.post(path, json=CHAT, headers=claims).status_code == 200
    assert len(rows(office, office.ann)) == 1 and rows(office, office.bob) == []

    assert browser.post(path, json=CHAT, headers={"Origin": "https://evil.example"}).is_error
    browser.post("/api/sign-out")
    assert browser.post(path, json=CHAT).status_code == 401
    assert len(rows(office, office.ann)) == 1


def test_it_is_closed_to_strangers_and_holds_only_the_listed_calls(customers, staff, office):
    stranger, ann = customers.browser(), customers.signed_in(office.ann.email)
    zoe = staff.signed_in("zoe@example.com")
    for method, path in CALLS:
        path = ROOT + path.replace("{model:path}", "fake-model")
        assert stranger.request(method, path, json=CHAT).status_code == 401, path
        assert zoe.request(method, path, json=CHAT).status_code in (404, 405), path
    for path in ("/v1/files", "/v1/organization/costs", "/v1/realtime", "/healthz", "/docs"):
        assert ann.get(ROOT + path).status_code == 404, path
    for model in ("..", "%2E%2E%2Forganization%2Fcosts", "a%2F..%2Fb", "."):
        found = ann.get(f"{ROOT}/v1/models/{model}")
        assert found.status_code == 404 or "fake-model" in found.text, model


def test_a_request_can_be_as_large_as_the_gateway_takes(customers, office):
    browser, path = customers.signed_in(office.ann.email), ROOT + "/v1/chat/completions"
    statuses = []
    for size in (MOST_BODY - 200, MOST_BODY, 2 * MOST_BODY):
        message = {"role": "user", "content": "x" * size}
        body = {"model": "fake-model", "max_tokens": 5, "messages": [message]}
        statuses.append(browser.post(path, json=body, timeout=30).status_code)
    assert statuses == [200, 413, 413]
    assert len(rows(office, office.ann)) == 1


def test_an_endless_upload_is_not_read_to_its_end(customers, office):
    browser, sent = customers.signed_in(office.ann.email), []

    def endless():
        while True:
            sent.append(1)
            yield b" " * 65536

    with contextlib.suppress(httpx2.WriteError, httpx2.RemoteProtocolError, httpx2.ReadError):
        assert browser.post("/api/keys", content=endless(), timeout=10).status_code == 413
    assert len(sent) < 1000
    assert len(browser.get("/api/keys").json()["data"]) == 1


class Slow:
    """A gateway that answers only when it is told to, and notices when its caller leaves."""

    def __init__(self):
        self.asked, self.go_on, self.left = (threading.Event() for _ in range(3))
        self.breaks = False

    def app(self) -> Starlette:
        async def answer(request):
            body = await request.json()
            self.asked.set()
            if not body.get("stream"):
                while (await request.receive())["type"] != "http.disconnect":
                    pass
                self.left.set()
            return StreamingResponse(self.words(), media_type="text/event-stream")

        return Starlette(routes=[Route("/v1/chat/completions", answer, methods=["POST"])])

    async def words(self):
        try:
            yield "data: one\n\n"
            while not self.go_on.is_set():  # noqa: ASYNC110 - another thread sets it
                await asyncio.sleep(0.005)
            if self.breaks:
                raise RuntimeError("The runner died")
            yield "data: two\n\n"
        except asyncio.CancelledError:
            self.left.set()
            raise


@pytest.fixture
def slow(portals, office):
    gateway = Slow()

    @contextmanager
    def streaming():
        with serving(gateway.app()) as port:
            browser = portals("customer", gateway_api_url=f"http://127.0.0.1:{port}").signed_in(
                office.ann.email
            )
            path = ROOT + "/v1/chat/completions"
            with browser.stream("POST", path, json={"stream": True}) as answer:
                yield answer, answer.iter_raw()

    gateway.streaming = streaming
    yield gateway
    gateway.go_on.set()


def test_words_arrive_as_they_are_made(slow):
    with slow.streaming() as (answer, arriving):
        assert answer.headers["content-type"].startswith("text/event-stream")
        assert answer.headers["x-accel-buffering"] == "no"
        assert next(arriving) == b"data: one\n\n"
        slow.go_on.set()
        assert next(arriving) == b"data: two\n\n"


def test_stopping_an_answer_stops_it_at_the_gateway(slow):
    with slow.streaming() as (_, arriving):
        next(arriving)
        assert not slow.left.is_set()
    assert slow.left.wait(5)


def test_an_answer_that_nobody_waits_for_is_closed_unread():
    class Found(httpx2.Response):
        closed_by_us = False

        async def aclose(self):
            self.closed_by_us = True

    async def gone():
        return {"type": "http.disconnect"}

    async def send(_):
        await asyncio.sleep(1)  # The browser takes nothing more.

    found = Found(200, content=b"data: one\n\n")
    asyncio.run(PassedOn(found)({"type": "http", "asgi": {"spec_version": "2.3"}}, gone, send))
    assert found.closed_by_us


def test_an_answer_that_breaks_off_is_not_taken_for_a_whole_one(slow, caplog):
    slow.breaks = True
    with slow.streaming() as (_, arriving):
        next(arriving)
        slow.go_on.set()
        with pytest.raises(httpx2.RemoteProtocolError):
            list(arriving)
    assert "playground_answer_broke_off" in caplog.text and "Echo" not in caplog.text


def test_leaving_before_the_answer_stops_it_at_the_gateway(portals, office):
    gateway = Slow()
    with serving(gateway.app()) as port:
        browser = portals("customer", gateway_api_url=f"http://127.0.0.1:{port}").signed_in(
            office.ann.email
        )
        with pytest.raises(httpx2.ReadTimeout):
            browser.post(ROOT + "/v1/chat/completions", json=CHAT, timeout=0.3)
        assert gateway.asked.is_set() and gateway.left.wait(5)


def test_a_gateway_that_is_down_or_refuses_the_portal_is_said_as_that(portals, office, caplog):
    path = ROOT + "/v1/chat/completions"
    down = portals("customer", gateway_api_url="http://127.0.0.1:9").signed_in(office.ann.email)
    with serving(create_gateway(settings=GatewaySettings(api_key="another"))) as port:
        other = portals("customer", gateway_api_url=f"http://127.0.0.1:{port}")
        for visitor in (down, other.signed_in(office.ann.email)):
            answer = visitor.post(path, json=CHAT)
            assert answer.status_code == 502
            assert "isn't answering" in answer.json()["error"]["message"]
    assert "key refused with 401" in caplog.text
