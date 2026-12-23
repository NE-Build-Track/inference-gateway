"""Prepaid balances: top-ups, holds, charges and refusals."""

import asyncio
import json
import sqlite3
import threading
from decimal import Decimal

import anthropic
import httpx2
import openai
import pytest
import websockets
from test_native_http import BODIES, setup
from test_realtime import MODEL, connect, gateway, refusal, serve, when

from inference_gateway import cli
from inference_gateway.adapters import realtime_socket
from inference_gateway.adapters.ledger import BALANCES, SCHEMA, SQLiteLedger
from inference_gateway.app import create_app
from inference_gateway.catalog import CatalogPrice
from inference_gateway.config import Settings
from inference_gateway.core.accounting import BalanceTooLow, Price
from inference_gateway.core.models import Finished
from inference_gateway.testing import FakeRealtimeBackend

CHAT = {"model": "fake-model", "messages": [{"role": "user", "content": "hi"}]}


class Customer:
    """A prepaid user of one model that costs $1 per token, and holds $5 while it runs."""

    def __init__(self, tmp_path, *, credit="0", price=None):
        self.ledger = SQLiteLedger(str(tmp_path / "retail.db"))
        million = Decimal(1_000_000)
        self.ledger.set_price(
            price or Price("v1", "fake-model", "usd", million, million, hold=Decimal(5))
        )
        self.id = self.ledger.create_user("Alice")
        self.key = self.ledger.create_key(self.id, "k", frozenset({"inference", "reports"}))[1]
        self.principal = self.ledger.authenticate(self.key)
        if Decimal(credit):
            self.ledger.credit(self.id, Decimal(credit), "opening", "op-open")

    def begin(self, request_id, unit="token"):
        model = MODEL if unit == "minute" else "fake-model"
        self.ledger.begin(request_id, self.principal, model, "fake", "openai", unit)

    @property
    def money(self):
        found = self.ledger.balance(self.id)
        return tuple(Decimal(found[k]) for k in ("balance", "held", "available"))

    def recorded(self):
        """The balance, added up again from the records it must always equal."""
        with self.ledger.connection() as db:
            credits = db.execute("SELECT amount FROM credits WHERE user_id=?", (self.id,))
            entries = db.execute(
                "SELECT e.amount FROM entries e JOIN requests r ON r.id=e.request_id "
                "WHERE r.user_id=? AND r.prepaid=1",
                (self.id,),
            )
            return sum(Decimal(r[0]) for r in credits) - sum(Decimal(r[0]) for r in entries)


def test_a_top_up_counts_once_and_its_record_is_final(tmp_path):
    alice = Customer(tmp_path)
    for _ in range(2):
        alice.ledger.credit(alice.id, Decimal("20.5"), "card", "op-1")
    assert alice.money == (Decimal("20.5"), 0, Decimal("20.5"))
    bob = alice.ledger.create_user("Bob")
    for user, amount, reason in [
        (alice.id, "21", "card"),
        (alice.id, "20.5", "other"),
        (bob, "20.5", "card"),
    ]:
        with pytest.raises(ValueError):
            alice.ledger.credit(user, Decimal(amount), reason, "op-1")
    for amount in ("0", "NaN", "Infinity", "1000000001"):
        with pytest.raises(ValueError):
            alice.ledger.credit(alice.id, Decimal(amount), "card", "op-2")
    with pytest.raises(ValueError):
        alice.ledger.credit("usr_missing", Decimal(1), "card", "op-2")
    alice.ledger.credit(alice.id, Decimal("-0.5"), "typed wrong", "op-3")
    assert alice.money[0] == alice.recorded() == 20
    assert [c["amount"] for c in alice.ledger.credits(alice.id)] == ["20.500000000", "-0.500000000"]
    for change in ("UPDATE credits SET amount='9'", "DELETE FROM credits"):
        with pytest.raises(sqlite3.IntegrityError), alice.ledger.connection() as db:
            db.execute(change)


def test_a_request_holds_money_and_then_pays_its_real_cost(tmp_path):
    alice = Customer(tmp_path, credit="12")
    alice.begin("a")
    alice.begin("b")
    assert alice.money == (12, 10, 2)
    with pytest.raises(BalanceTooLow):
        alice.begin("c")
    alice.ledger.record_usage("a", Finished("stop", 1, 2))
    alice.ledger.outcome("a", "succeeded")
    assert alice.money == (9, 5, 4)
    alice.ledger.outcome("b", "disconnected")  # Nothing measured: the hold goes back.
    assert alice.money == (9, 0, 9)
    alice.ledger.record_usage("b", Finished("stop", 10, 2))  # Found later, and more than is left.
    alice.ledger.record_usage("b", Finished("stop", 10, 2))
    assert alice.money == (-3, 0, -3)
    with pytest.raises(BalanceTooLow):
        alice.begin("d")
    alice.ledger.adjustment("b", Decimal(-12), "refund", "fix-1")
    alice.ledger.adjustment("b", Decimal(-12), "refund", "fix-1")
    assert alice.money[0] == alice.recorded() == 9


def test_an_adjustment_in_another_currency_leaves_the_balance_alone(tmp_path):
    free = Price("v1", "fake-model", "eur", Decimal(0), Decimal(0), hold=Decimal(0))
    alice = Customer(tmp_path, credit="5", price=free)
    alice.begin("a")
    for amount in (1, -1):
        with pytest.raises(ValueError, match="priced in eur, and the user's balance is in usd"):
            alice.ledger.adjustment("a", Decimal(amount), "refund", "fix-1")
    assert alice.money[0] == alice.recorded() == 5
    alice.ledger.set_billing(alice.id, "unlimited")
    alice.begin("b")
    alice.ledger.adjustment("b", Decimal(1), "fee", "fix-1")  # It moves no balance.
    assert alice.money[0] == alice.recorded() == 5


def test_simultaneous_requests_cannot_hold_the_same_money(tmp_path):
    alice = Customer(tmp_path, credit="5")
    start, admitted, refused = threading.Barrier(8), [], []

    def one(name):
        start.wait()
        try:
            alice.begin(name)
            admitted.append(name)
        except BalanceTooLow:
            refused.append(name)

    threads = [threading.Thread(target=one, args=(f"r{n}",)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert (len(admitted), len(refused)) == (1, 7)


def test_the_command_line_tops_up_and_shows_a_balance(tmp_path, monkeypatch, capsys):
    def run(*args):
        monkeypatch.setattr("sys.argv", ["gateway", "--db", str(tmp_path / "cli.db"), *args])
        cli.main()
        return json.loads(capsys.readouterr().out)

    user = run("users", "create", "Alice")["user_id"]
    add = ("credits", "add", user, "10", "--reason", "card", "--operation-id", "op-1")
    run(*add)
    assert run(*add) == run("users", "balance", user)
    assert run("users", "balance", user) == {
        "billing": "prepaid",
        "currency": "usd",
        "balance": "10.000000000",
        "held": "0",
        "available": "10.000000000",
    }
    assert len(run("credits", "list", user)) == 1
    run("users", "billing", user, "unlimited")
    assert run("users", "list")[0]["billing"] == "unlimited"
    rates = ("--input-per-million", "1", "--output-per-million", "2")
    run("prices", "set", "--model", "m", "--version", "v1", *rates, "--hold", "0.2")
    assert run("prices", "list")[0]["hold"] == "0.2"


def test_a_price_that_holds_nothing_still_needs_a_balance_in_its_currency(tmp_path):
    million = Decimal(1_000_000)

    def customer(name, currency, credit):
        (folder := tmp_path / name).mkdir()
        price = Price("v1", "fake-model", currency, million, million, hold=Decimal(0))
        return Customer(folder, credit=credit, price=price)

    for refused in (customer("euro", "eur", "5"), customer("empty", "usd", "0")):
        with pytest.raises(BalanceTooLow):
            refused.begin("a")
    alice = customer("alice", "usd", "0.5")
    alice.begin("a")
    alice.begin("b")  # Nothing is held, so both start on the same money.
    assert alice.money == (Decimal("0.5"), 0, Decimal("0.5"))
    alice.ledger.record_usage("a", Finished("stop", 1, 0))
    with pytest.raises(BalanceTooLow):
        alice.begin("c")


def test_a_crash_leaves_no_hold(tmp_path):
    alice = Customer(tmp_path, credit="5")
    alice.begin("a")
    alice.ledger.recover()
    assert alice.money == (5, 0, 5)


def test_free_models_other_currencies_and_unlimited_users(tmp_path):
    alice = Customer(tmp_path)
    alice.ledger.set_price(Price("free", "fake-model", "usd", Decimal(0), Decimal(0)))
    alice.begin("free")
    alice.ledger.set_price(Price("eur", "fake-model", "eur", Decimal(1), Decimal(1)))
    alice.ledger.credit(alice.id, Decimal(100), "card", "op")
    with pytest.raises(BalanceTooLow, match="priced in eur, and your balance is in usd"):
        alice.begin("foreign")
    alice.ledger.set_billing(alice.id, "unlimited")
    alice.begin("later")
    alice.ledger.record_usage("later", Finished("stop", 1_000_000, 0))
    assert alice.money == (100, 0, 100)  # An unlimited user's charges aren't taken from it.
    assert alice.recorded() == 100


def test_users_from_before_balances_stay_unlimited(tmp_path):
    path = str(tmp_path / "old.db")
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO users(id,name) VALUES ('usr_old','Old')")
        db.execute(
            "INSERT INTO prices(version,model,currency,input_rate,output_rate) "
            "VALUES ('v1','fake-model','usd','1','2')"
        )
        db.execute("PRAGMA user_version=5")
    ledger = SQLiteLedger(path)
    key = ledger.create_key("usr_old", "k", frozenset({"inference"}))[1]
    ledger.begin("r", ledger.authenticate(key), "fake-model", "fake", "openai")
    assert ledger.balance("usr_old")["billing"] == "unlimited"
    assert ledger.balance(ledger.create_user("New"))["billing"] == "prepaid"
    # The stored price is the one a catalog without `hold` gives, so an upgrade still starts.
    price = CatalogPrice(version="v1", input_per_million=1, output_per_million=2).of("fake-model")
    assert ledger.seed_prices([price]) == ()
    assert "hold" in BALANCES


async def test_the_sdks_are_refused_as_by_openai_and_anthropic(tmp_path):
    alice = Customer(tmp_path, credit="4.99")
    app = create_app(settings=Settings(accounting_db=alice.ledger.path))
    calls = []

    async def count(request):
        calls.append(request.url.path)

    async with app.router.lifespan_context(app):
        http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), event_hooks={"request": [count]}
        )
        async with http:
            # Both SDKs keep their default retries, and neither uses one.
            first = openai.AsyncOpenAI(api_key=alice.key, base_url="http://t/v1", http_client=http)
            with pytest.raises(openai.RateLimitError) as spent:
                await first.chat.completions.create(**CHAT)
            assert (spent.value.type, spent.value.code) == (
                "insufficient_quota",
                "credit_balance_exhausted",
            )
            with pytest.raises(openai.RateLimitError):
                await first.responses.create(model="fake-model", input="hi", store=False)
            second = anthropic.AsyncAnthropic(
                api_key=alice.key, base_url="http://t", http_client=http
            )
            with pytest.raises(anthropic.APIStatusError) as spent:
                await second.messages.create(**CHAT, max_tokens=10)
            assert spent.value.status_code == 402
            assert spent.value.body["error"]["type"] == "billing_error"
            assert calls == ["/v1/chat/completions", "/v1/responses", "/v1/messages"]

            alice.ledger.credit(alice.id, Decimal("0.01"), "card", "op-2")
            answer = await first.chat.completions.create(**CHAT)
    cost = answer.usage.total_tokens
    assert alice.money == (5 - cost, 0, 5 - cost)


@pytest.mark.parametrize("endpoint,status", [("chat_completions", 429), ("systemone", 402)])
async def test_a_refused_native_request_creates_no_job(tmp_path, endpoint, status):
    app, engine, ledger, _ = setup(endpoint, b"{}", tmp_path=tmp_path)
    user = ledger.create_user("Prepaid")
    key = ledger.create_key(user, "k", frozenset({"inference"}))[1]
    path = "/v1/systemone" if endpoint == "systemone" else "/v1/chat/completions"
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://t"
        ) as client:
            response = await client.post(
                path, json=BODIES[endpoint], headers={"Authorization": f"Bearer {key}"}
            )
    assert response.status_code == status, response.text
    assert response.headers["x-should-retry"] == "false"
    assert engine.jobs.requests == []


# --- Realtime: $60 a minute, so a dollar a second ---


def caller(tmp_path, credit):
    return Customer(tmp_path, credit=credit, price=Price.by_minute("m1", MODEL, "usd", Decimal(60)))


async def test_a_session_needs_its_first_minute(tmp_path):
    alice, backend = caller(tmp_path, "59"), FakeRealtimeBackend()
    async with serve(gateway(backend, alice)) as (host, _):
        status, error, _ = await refusal(host, key=alice.key)
        assert (status, error["code"]) == (429, "credit_balance_exhausted")
        assert backend.sessions == []


def test_a_session_holds_its_time_and_one_more_minute(tmp_path):
    alice = caller(tmp_path, "100")
    alice.begin("s", "minute")
    assert alice.money == (100, 60, 40)
    assert alice.ledger.extend_hold("s", 30) and alice.money == (100, 90, 10)
    assert not alice.ledger.extend_hold("s", 41) and alice.money == (100, 90, 10)
    alice.ledger.record_session("s", 41, None)
    alice.ledger.outcome("s", "succeeded")
    assert alice.money == (59, 0, 59) and alice.recorded() == 59


async def test_a_session_ends_when_the_money_does(tmp_path, monkeypatch):
    monkeypatch.setattr(realtime_socket, "FUNDS_SECONDS", 0.05)
    alice, backend = caller(tmp_path, "61"), FakeRealtimeBackend()
    async with serve(gateway(backend, alice)) as (host, _):
        async with asyncio.timeout(10), connect(host, key=alice.key) as socket:
            frames = []
            with pytest.raises(websockets.ConnectionClosedError):
                while True:
                    frames.append(await socket.recv())
            assert '"credit_balance_exhausted"' in frames[-1]
            assert (socket.close_code, socket.close_reason) == (1008, "credit_balance_exhausted")
        await when(lambda: alice.money[1] == 0)
    balance, held, _ = alice.money
    assert held == 0 and 58 <= balance < 61 and balance == alice.recorded()


def broken(alice, monkeypatch, failures=None):
    """The balance check fails, every time or the first `failures` times."""
    real, calls = type(alice.ledger).extend_hold, []

    def extend(self, *args):
        calls.append(args)
        if failures is None or len(calls) <= failures:
            raise sqlite3.OperationalError("database is locked")
        return real(self, *args)

    monkeypatch.setattr(type(alice.ledger), "extend_hold", extend)
    return calls


def quick(monkeypatch, ahead):
    monkeypatch.setattr(realtime_socket, "FUNDS_SECONDS", 0.2)
    monkeypatch.setattr(realtime_socket, "FUNDS_RETRY_SECONDS", 0.1)
    monkeypatch.setattr(realtime_socket, "SESSION_AHEAD", ahead)


async def test_a_session_ends_before_the_time_it_could_not_check(tmp_path, monkeypatch):
    quick(monkeypatch, 3)
    alice, backend = caller(tmp_path, "61"), FakeRealtimeBackend()
    calls = broken(alice, monkeypatch)
    async with serve(gateway(backend, alice)) as (host, _):
        async with asyncio.timeout(10), connect(host, key=alice.key) as socket:
            await socket.wait_closed()
            assert (socket.close_code, socket.close_reason) == (1011, "balance_unavailable")
        await when(lambda: alice.money[1] == 0)
    assert len(calls) > 5 and backend.sessions[0].closed
    assert 58 <= alice.money[0] <= 59 and alice.money[0] == alice.recorded()


@pytest.mark.parametrize("why", ["spent", "expired"])
async def test_nothing_passes_after_the_charged_time(monkeypatch, why):
    """A slow client takes a while to accept the error and the close."""
    monkeypatch.setattr(realtime_socket, "FUNDS_SECONDS", 0.2)
    passed, late = [], []

    class SlowClient:
        async def receive(self):
            await asyncio.sleep(0.01)
            return {"type": "websocket.receive", "text": "{}"}

        async def send_text(self, text):
            if text != "{}":
                await self.close()

        async def close(self, *_):
            before = len(passed)
            await asyncio.sleep(0.2)
            late.append(len(passed) - before)

    class Runner:
        max_seconds = 1 if why == "expired" else 60
        allows_mcp = True

        async def send(self, frame):
            passed.append(frame)

        async def receive(self):
            await asyncio.sleep(0.01)
            passed.append("{}")
            return "{}"

    async def spent(_):
        return False

    call = realtime_socket._Call(SlowClient(), spent if why == "spent" else None)
    assert await call.run(Runner()) == "succeeded"
    assert call.code == 1008 and passed
    assert late == ([0, 0] if why == "spent" else [0])


async def test_a_check_that_hangs_ends_the_session_too(tmp_path, monkeypatch):
    quick(monkeypatch, 2)
    alice, backend = caller(tmp_path, "61"), FakeRealtimeBackend()
    release = threading.Event()
    monkeypatch.setattr(type(alice.ledger), "extend_hold", lambda *_: release.wait(10))
    async with serve(gateway(backend, alice)) as (host, _):
        async with asyncio.timeout(5), connect(host, key=alice.key) as socket:
            try:
                async with asyncio.timeout(3):
                    while not backend.sessions[0].closed:  # noqa: ASYNC110 - the fake's flag
                        await asyncio.sleep(0.01)
            finally:
                release.set()
            await socket.wait_closed()
            assert (socket.close_code, socket.close_reason) == (1011, "balance_unavailable")


async def test_a_session_outlives_a_few_failed_checks(tmp_path, monkeypatch):
    quick(monkeypatch, 3)
    alice, backend = caller(tmp_path, "100"), FakeRealtimeBackend()
    calls = broken(alice, monkeypatch, failures=3)
    async with serve(gateway(backend, alice)) as (host, _):
        async with connect(host, key=alice.key) as socket:
            await asyncio.sleep(2.5)
            await socket.ping()
        assert socket.close_code == 1000 and len(calls) > 4


async def test_an_unlimited_session_ignores_a_broken_check(tmp_path, monkeypatch):
    quick(monkeypatch, 1)
    alice, backend = caller(tmp_path, "0"), FakeRealtimeBackend()
    alice.ledger.set_billing(alice.id, "unlimited")
    calls = broken(alice, monkeypatch)
    async with serve(gateway(backend, alice)) as (host, _):
        async with connect(host, key=alice.key) as socket:
            await asyncio.sleep(0.5)
            await socket.ping()
        assert socket.close_code == 1000 and not calls


async def test_a_session_cancelled_while_it_is_admitted_holds_nothing(tmp_path, monkeypatch):
    alice, backend = caller(tmp_path, "100"), FakeRealtimeBackend()
    real, entered, release = type(alice.ledger).begin, threading.Event(), threading.Event()

    def slow(self, *args):
        entered.set()
        release.wait(5)
        return real(self, *args)

    monkeypatch.setattr(type(alice.ledger), "begin", slow)
    app = gateway(backend, alice)
    scope = {
        "type": "websocket",
        "scheme": "ws",
        "path": "/v1/realtime",
        "raw_path": b"/v1/realtime",
        "query_string": f"model={MODEL}".encode(),
        "headers": [(b"authorization", f"Bearer {alice.key}".encode())],
        "subprotocols": [],
        "extensions": {"websocket.http.response": {}},
    }

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        raise AssertionError(message)

    async with app.router.lifespan_context(app):
        call = asyncio.create_task(app(scope, receive, send))
        await when(entered.is_set)
        call.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await call
    with alice.ledger.connection() as db:
        rows = [tuple(r) for r in db.execute("SELECT outcome,hold FROM requests")]
    assert rows == [("disconnected", None)] and backend.sessions == []


async def test_an_unlimited_session_is_never_cut_off(tmp_path, monkeypatch):
    monkeypatch.setattr(realtime_socket, "FUNDS_SECONDS", 0.02)
    alice, backend = caller(tmp_path, "0"), FakeRealtimeBackend()
    alice.ledger.set_billing(alice.id, "unlimited")
    async with serve(gateway(backend, alice)) as (host, _):
        async with connect(host, key=alice.key) as socket:
            await asyncio.sleep(0.2)
            await socket.ping()
        assert socket.close_code == 1000
