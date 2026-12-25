"""A database that is locked, or a full disk, delays a charge and never loses it."""

import asyncio
import json
import logging
import sqlite3
from contextlib import contextmanager
from decimal import Decimal

import httpx2
import pytest
from livepeer_builder.testing import Reply
from test_native_http import setup
from test_realtime import connect, refusal, serve, when

from inference_gateway.accounting import reconciliation_loop
from inference_gateway.adapters import ledger as ledgers
from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.adapters.ledger_writer import LedgerWriter
from inference_gateway.app import create_app
from inference_gateway.config import Settings
from inference_gateway.core.accounting import LedgerUnavailable, Observation, Price
from inference_gateway.core.models import BlockEnd, BlockStart, Delta, Finished
from inference_gateway.testing import FakeRealtimeBackend

CHAT = {"model": "fake-model", "messages": [{"role": "user", "content": "hi"}]}
USED = Finished("stop", 1000, 1000)


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(ledgers, "BUSY_SECONDS", 0.05)
    ledger = SQLiteLedger(str(tmp_path / "retail.db"))
    user = ledger.create_user("Alice")
    ledger.credit(user, Decimal(1), "First", "first")
    _, secret = ledger.create_key(user, "test", frozenset({"inference"}))
    ledger.set_price(Price("v1", "fake-model", "usd", Decimal(100), Decimal(100)))
    return ledger, user, secret


@contextmanager
def locked(ledger):
    """As a long backup or a repair by hand would hold it."""
    other = sqlite3.connect(ledger.path, isolation_level=None, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")
    try:
        yield
    finally:
        other.rollback()
        other.close()


def begun(ledger, secret, request_id="req_1"):
    ledger.begin(request_id, ledger.authenticate(secret), "fake-model", "fake", "openai")
    return request_id


def requests(ledger):
    with sqlite3.connect(ledger.path) as db:
        return db.execute(
            "SELECT outcome,billing_status,hold FROM requests ORDER BY created"
        ).fetchall()


def events(caplog):
    return [json.loads(r.getMessage()) for r in caplog.records if r.getMessage()[0] == "{"]


class Paused:
    """Answers once it is told to, so that a test can lock the database in between."""

    def __init__(self):
        self.running, self.go_on = asyncio.Event(), asyncio.Event()

    async def stream(self, request):
        yield BlockStart(0)
        self.running.set()
        await self.go_on.wait()
        yield Delta(0, "Hello")
        yield BlockEnd(0)
        yield USED


async def test_a_locked_database_delays_the_charge_and_not_the_answer(book):
    ledger, user, secret = book
    backend = Paused()
    app = create_app(backend, settings=Settings(accounting_db=ledger.path))
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
            headers={"Authorization": "Bearer " + secret},
        ) as client,
    ):
        call = asyncio.create_task(client.post("/v1/chat/completions", json=CHAT))
        await asyncio.wait_for(backend.running.wait(), 5)
        with locked(ledger):
            backend.go_on.set()
            answer = await call
            assert answer.status_code == 200 and "Hello" in answer.text
            # Money that is owed can't be spent again: nobody starts until the charge is in.
            refused = await client.post("/v1/chat/completions", json=CHAT)
            assert refused.status_code == 503
            assert requests(ledger) == [("running", "pending", "0.05")]
        assert (await client.post("/v1/chat/completions", json=CHAT)).status_code == 200
        assert requests(ledger) == [("succeeded", "charged", None)] * 2
        assert Decimal(ledger.balance(user)["balance"]) == Decimal("0.6")


async def test_a_locked_database_refuses_a_passed_through_request_before_it_runs(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(ledgers, "BUSY_SECONDS", 0.05)
    reply = Reply(
        content_type="application/json",
        chunks=(b'{"usage": {"prompt_tokens": 5, "completion_tokens": 3}}',),
        headers=(("Content-Type", "application/json"),),
    )
    app, engine, ledger, secret = setup("chat_completions", reply, tmp_path)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer " + secret},
        ) as client,
    ):
        body = CHAT | {"model": "m"}
        with locked(ledger):
            refused = await client.post("/v1/chat/completions", json=body)
            assert refused.status_code == 503 and refused.json()["error"]["type"] == "api_error"
        assert not engine.jobs.requests and requests(ledger) == []
        assert (await client.post("/v1/chat/completions", json=body)).status_code == 200
    assert requests(ledger) == [("succeeded", "charged", None)]


async def test_kept_writes_are_applied_in_order_and_once(book, caplog):
    ledger, user, secret = book
    caplog.set_level(logging.INFO, logger="inference_gateway")
    writer, request_id = LedgerWriter(), begun(ledger, secret)
    with locked(ledger):
        writer.send(ledger.record_usage, request_id, USED)
        writer.send(ledger.outcome, request_id, "succeeded")
        await writer.keep(ledger.record_usage, request_id, USED)  # Returns, though it must wait.
        await writer.flush()
        with pytest.raises(LedgerUnavailable):
            await writer.write(
                ledger.begin, "req_2", ledger.authenticate(secret), "fake-model", "fake", "openai"
            )
    await writer.write(lambda: None)
    assert requests(ledger) == [("succeeded", "charged", None)]
    assert Decimal(ledger.balance(user)["balance"]) == Decimal("0.8")
    assert events(caplog) == [
        {"event": "ledger_write_delayed", "write": "record_usage", "request_id": request_id},
        {"event": "ledger_caught_up", "writes": 3},
    ]
    writer.close()


async def test_a_quiet_gateway_catches_up_by_itself(book, monkeypatch):
    ledger, _, secret = book
    writer, request_id = LedgerWriter(), begun(ledger, secret)

    class Source:
        async def observe(self, *_):
            return Observation("none")

    real, pauses = asyncio.sleep, []

    async def soon(seconds):
        pauses.append(seconds)
        await real(0.01)

    with locked(ledger):
        await writer.keep(ledger.record_usage, request_id, USED)
        monkeypatch.setattr("inference_gateway.accounting.asyncio.sleep", soon)
        loop = asyncio.create_task(reconciliation_loop(ledger, "fake", Source(), writer))
        for _ in range(200):
            if len(pauses) >= 2:
                break
            await real(0.01)
        assert len(pauses) >= 2
        assert requests(ledger)[0][1] == "pending"
    for _ in range(200):
        if requests(ledger)[0][1] == "charged":
            break
        await real(0.01)
    caught_up = requests(ledger)
    loop.cancel()
    writer.close()  # This would catch up as well.
    assert caught_up == [("running", "charged", None)]


async def test_only_a_database_that_may_recover_is_waited_for(book, caplog):
    ledger, _, secret = book
    writer, request_id = LedgerWriter(), begun(ledger, secret)

    def broken(request_id):
        with ledger.connection() as db:
            db.execute("SELECT secret FROM nowhere")

    with locked(ledger):
        writer.send(ledger.bind_job, request_id, "job_1")
        writer.send(broken, request_id)
        writer.send(ledger.outcome, request_id, "failed")
        await writer.flush()
    writer.send(broken, request_id)
    await writer.write(lambda: None)
    writer.close()
    # A write that can never work is named and let go, and doesn't hold up the ones behind it.
    assert requests(ledger)[0][0] == "failed"
    failed = {"event": "ledger_write_failed", "write": "broken", "request_id": request_id}
    assert events(caplog).count(failed) == 2 and "nowhere" not in caplog.text


@pytest.mark.parametrize("freed", [True, False])
async def test_stopping_tries_once_more_and_names_what_is_lost(book, caplog, freed):
    ledger, _, secret = book
    writer, request_id = LedgerWriter(), begun(ledger, secret)
    with locked(ledger):
        writer.send(ledger.record_usage, request_id, USED)
        writer.send(ledger.outcome, request_id, "succeeded")
        await writer.flush()
        if not freed:
            await asyncio.to_thread(writer.close)
    writer.close()
    lost = [e["write"] for e in events(caplog) if e["event"] == "ledger_write_failed"]
    if freed:
        assert requests(ledger) == [("succeeded", "charged", None)] and lost == []
    else:
        assert requests(ledger)[0][0] == "running" and lost == ["record_usage", "outcome"]
        await writer.write(lambda: None)  # They aren't tried again by a later start.
        assert requests(ledger)[0][0] == "running"
        writer.close()


async def test_a_full_disk_is_waited_for_too(book):
    ledger, _, secret = book
    writer, request_id = LedgerWriter(), begun(ledger, secret)
    full = [True]

    def record(request_id):
        if full.pop() if full else False:
            error = sqlite3.OperationalError("database or disk is full")
            error.sqlite_errorcode = sqlite3.SQLITE_FULL
            raise error
        ledger.record_usage(request_id, USED)

    await writer.keep(record, request_id)
    assert requests(ledger)[0][1] == "pending"
    await writer.write(lambda: None)
    assert requests(ledger)[0][1] == "charged"
    writer.close()


async def test_a_voice_session_that_ends_meanwhile_is_charged(book):
    ledger, user, secret = book
    ledger.set_price(Price.by_minute("m1", "fake-realtime", "usd", Decimal("0.60")))
    backend = FakeRealtimeBackend()
    app = create_app(settings=Settings(accounting_db=ledger.path), realtime_backend=backend)
    async with serve(app) as (host, _):
        async with connect(host, key=secret) as client:
            await client.recv()
            with locked(ledger):
                await client.close()
                await when(lambda: backend.sessions[0].closed)
                status = 429
                while status == 429:  # Until the first session has let go of its place.
                    status, error, _ = await refusal(host, key=secret)
                assert status == 503 and "right now" in error["message"]
                assert [row[:2] for row in requests(ledger)] == [("running", "pending")]
        async with connect(host, key=secret) as client:  # Admitted once the charge is in.
            await client.recv()
            first, second = requests(ledger)
            assert first[0] != "running" and first[1:] == ("charged", None)
            assert second[0] == "running" and second[2] is not None
            assert Decimal(ledger.balance(user)["balance"]) == Decimal("0.99")
