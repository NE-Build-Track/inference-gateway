"""The gateway's allowance and runners: read, added to and watched through a real engine whose
payment provider is a fake."""

import asyncio
import json
import logging
import sqlite3
from contextlib import asynccontextmanager
from decimal import Decimal

import httpx2
import pytest
from livepeer_builder import EngineSupply, ProviderUnavailable
from livepeer_builder.contracts.discovery import PriceInfo
from livepeer_builder.errors import ProviderError, ProviderOutcomeUnknown
from livepeer_builder.testing import FakeAllocationManager, FixedClock, make_engine, runner
from runner_helpers import allot, runner_metadata
from test_admin_api import Office

from inference_gateway import allowance as watching
from inference_gateway.adapters import ledger as ledger_module
from inference_gateway.adapters.admin_api import create_admin_app
from inference_gateway.app import create_app
from inference_gateway.backends.supply import UNREADABLE, LivepeerSupply
from inference_gateway.config import LivepeerSettings, ModelRoute, Settings
from inference_gateway.core.supply import SupplyUnavailable
from inference_gateway.runtime import ALLOTTER_ID, load_livepeer_settings
from inference_gateway.testing import FakeSupply

URL = "/admin/allowance"
ADD = URL + "/additions"
STAFF = {"X-Staff-Email": "zoe@example.com"}


class Books(Office):
    """An office over a real engine that was allotted 5 of its grant's 30 dollars."""

    def __init__(self, tmp_path, engine, grants, settings):
        super().__init__(tmp_path)
        self.engine, self.grants, self.settings = engine, grants, settings
        self.supply = LivepeerSupply(engine, settings, frozenset(), ALLOTTER_ID)
        self.app = create_admin_app(self.ledger, None, self.supply)

    @property
    def allocation(self):
        (held,) = self.grants.allocations.values()
        return held

    async def ask(self, method="GET", url=URL, body=None):
        async with self.client(app=self.app) as http:
            return await http.request(method, url, json=body, headers=STAFF)

    async def add(self, amount="10", operation="op-1"):
        return await self.ask("POST", ADD, {"amount": amount, "operation_id": operation})


@asynccontextmanager
async def books(tmp_path, runners=(), clock=None, **settings):
    grants = FakeAllocationManager()
    grants.add_grant("default", 30)
    options = LivepeerSettings(allotment_usd=Decimal(5), **settings)
    supply = EngineSupply(allocation_manager=grants, clock=clock or FixedClock())
    async with make_engine(runners=list(runners), supply=supply) as engine:
        await allot(engine)
        yield Books(tmp_path, engine, grants, options)


async def test_the_allowance_is_what_the_provider_says(tmp_path):
    async with books(tmp_path) as office:
        office.allocation.spent = Decimal("1.2345678901234")
        found = await office.ask()
        assert found.json() == {
            "status": "active",
            "currency": "usd",
            "granted": "5.000000000",
            "spent": "1.234567890",
            "available": "3.765432109",  # Rounded down: never more than there is.
            "warn_below": "1",
            "low": False,
        }


async def test_an_addition_counts_once_and_names_who_made_it(tmp_path):
    async with books(tmp_path) as office:
        assert (await office.add("10")).json() == {"ok": True}
        assert (await office.add("10.00")).is_success  # The same amount, written otherwise.
        assert office.allocation.granted == 15 and office.grants.unallocated("default") == 15
        (change,) = office.ledger.changes()
        assert (change["action"], change["actor"]) == ("allowance.add", office.key_id)
        assert change["staff"] == "zoe@example.com"
        assert change["detail"] == {"amount": "10", "operation_id": "op-1"}
        other = await office.add("11")
        assert other.status_code == 409 and "another amount" in other.text
        assert (await office.add("1", "op-2")).is_success
        assert office.allocation.granted == 16 and len(office.ledger.changes()) == 2


@pytest.mark.parametrize(
    "amount", ["0", "-1", "0.0000001", "1000000001", "NaN", "Infinity", "lots", None]
)
async def test_an_amount_that_cannot_be_added_never_leaves_the_gateway(tmp_path, amount):
    async with books(tmp_path) as office:
        refused = await office.add(amount)
        assert refused.status_code == 400 and '"amount: ' in refused.text
        assert office.grants.calls == ["create_key_for_grant"] and not office.ledger.changes()


async def test_a_spent_allowance_works_again_after_an_addition(tmp_path):
    async with books(tmp_path) as office:
        office.allocation.spent, office.allocation.status = Decimal(5), "exhausted"
        found = (await office.ask()).json()
        assert (found["status"], found["low"]) == ("exhausted", True)
        assert (await office.add()).is_success
        found = (await office.ask()).json()
        assert (found["status"], found["low"]) == ("active", False)
        assert Decimal(found["available"]) == 10


async def test_a_grant_with_too_little_left_refuses(tmp_path):
    async with books(tmp_path) as office:
        refused = await office.add("26")
        assert refused.status_code == 400
        assert "Check that the grant" in refused.text and "insufficient" not in refused.text
        assert not office.ledger.changes() and office.allocation.granted == 5
        # Nothing was added under this ID, so it is free for an amount that fits.
        assert (await office.add("25")).is_success
        assert office.allocation.granted == 30


@pytest.mark.parametrize(
    ("error", "says"),
    [
        (ProviderOutcomeUnknown("secret-host timed out"), "hasn't confirmed"),
        (ProviderError(500, "secret-host broke"), "hasn't confirmed"),
        (ProviderError(408, "secret-host slow"), "hasn't confirmed"),
        (ProviderUnavailable("secret-host is down"), "nothing was added"),
    ],
)
async def test_an_addition_without_an_answer_is_safe_to_send_again(tmp_path, error, says):
    clock = FixedClock()
    async with books(tmp_path, clock=clock) as office:
        office.grants.fail_once("top_up_allocation", error)
        answer = await office.add()
        assert answer.status_code == 503 and says in answer.text
        assert "secret-host" not in answer.text and not office.ledger.changes()
        clock.advance(60)
        early = await office.add()
        assert early.status_code == 503 and "Wait two minutes" in early.text
        clock.advance(61)
        assert (await office.add()).is_success and (await office.add()).is_success
        assert office.allocation.granted == 15 and len(office.ledger.changes()) == 1


async def test_an_addition_whose_answer_was_lost_is_not_made_twice(tmp_path):
    clock = FixedClock()
    async with books(tmp_path, clock=clock) as office:
        real = office.grants.top_up_allocation

        async def lost(*args):
            office.grants.top_up_allocation = real
            await real(*args)
            raise ProviderOutcomeUnknown("no answer")

        office.grants.top_up_allocation = lost
        assert (await office.add()).status_code == 503
        assert office.allocation.granted == 15 and not office.ledger.changes()
        clock.advance(121)
        assert (await office.add()).is_success
        assert office.allocation.granted == 15 and len(office.ledger.changes()) == 1


async def test_a_change_log_that_cannot_be_written_is_no_success(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger_module, "BUSY_SECONDS", 0.05)
    async with books(tmp_path) as office:
        with sqlite3.connect(office.ledger.path, isolation_level=None) as other:
            other.execute("BEGIN IMMEDIATE")
            answer = await office.add()
            assert answer.status_code == 503 and "was added, but the change log" in answer.text
            other.execute("ROLLBACK")
        assert not office.ledger.changes()
        assert (await office.add()).is_success
        assert office.allocation.granted == 15 and len(office.ledger.changes()) == 1


async def test_an_unreadable_provider_says_so_without_its_own_words(tmp_path):
    async with books(tmp_path) as office:
        for error in (ProviderUnavailable("secret-host"), ProviderError(500, "secret-host")):
            office.grants.fail_once("read_allocation", error)
            answer = await office.ask()
            assert answer.status_code == 503 and answer.json()["error"]["type"] == "api_error"
            assert answer.json()["error"]["message"] == UNREADABLE


async def test_a_gateway_without_a_network_says_so(tmp_path):
    office = Office(tmp_path)
    async with office.client() as http:
        body = {"amount": "1", "operation_id": "op"}
        for answer in (
            await http.get(URL),
            await http.get("/admin/runners"),
            await http.post(ADD, json=body),
        ):
            assert answer.status_code == 503 and "no allowance and no runners" in answer.text
    assert not office.ledger.changes()


async def test_only_an_admin_key_reaches_the_allowance(tmp_path):
    async with books(tmp_path) as office:
        _, portal = office.key(office.operator, "portal")
        for key in (office.theirs, portal):
            async with office.client(key, office.app) as http:
                body = {"amount": "1", "operation_id": "op"}
                assert (await http.get(URL)).status_code == 403
                assert (await http.post(ADD, json=body)).status_code == 403
                assert (await http.get("/admin/runners")).status_code == 403
        assert office.allocation.granted == 5


# --- The runners ---

ROUTES = (
    ModelRoute(name="m", app="chat"),
    ModelRoute(name="old", app="old", mode="validated"),
    ModelRoute(name="talk", app="talk", mode="realtime"),
    ModelRoute(name="nobody", app="nobody"),
)


def found_runner(app, url, metadata=None, **changes):
    return runner(app, url, metadata=metadata).model_copy(update=changes)


PRICE = PriceInfo(price_usd=Decimal("1.388888888888889e-05"), currency="wei", unit="seconds")


async def test_every_model_is_listed_with_the_runners_found_for_it(tmp_path):
    found = [
        found_runner(
            "chat",
            "https://one.example:9000/apps/x",
            runner_metadata("m", ("chat_completions", "messages")),
            orchestrator_url="https://one.example:9000",
            capacity=4,
            capacity_available=0,
            price_info=PRICE,
        ),
        found_runner("chat", "https://two.example/x", runner_metadata("other")),
        found_runner("old", "https://three.example/x", '{"model_name":"old"}'),
        found_runner("old", "https://six.example/x", '{"model_name":"older"}'),
        found_runner("talk", "https://four.example/x", mode="persistent"),
        found_runner("talk", "https://five.example/x"),
    ]
    async with books(tmp_path, found, routes=ROUTES) as office:
        answer = (await office.ask(url="/admin/runners")).json()
        assert answer["fresh"] is True and answer["observed"] > 0
        chat, old, talk, nobody = answer["data"]
        assert (chat["model"], chat["app"], chat["mode"]) == ("m", "chat", "native")
        assert chat["runners"][0] == {
            "orchestrator": "https://one.example:9000",
            "endpoints": ["chat_completions", "messages"],
            "capacity": 4,
            "free": 0,
            "price_usd": "0.00001388888888888889",
            "unit": "seconds",
        }
        assert chat["runners"][1]["endpoints"] == []
        assert [r["endpoints"] for r in old["runners"]] == [["chat_completions"], []]
        assert [r["endpoints"] for r in talk["runners"]] == [["realtime"], []]
        assert nobody == {"model": "nobody", "app": "nobody", "mode": "native", "runners": []}


# --- The warning ---


def lines(caplog):
    return [
        (r.levelno, json.loads(r.message))
        for r in caplog.records
        if r.name == "inference_gateway" and '"allowance_' in r.message
    ]


async def test_a_shortage_is_logged_when_it_starts_worsens_and_ends(caplog):
    caplog.set_level(logging.INFO, "inference_gateway")
    supply, state = FakeSupply("10", "0", "2"), "enough"

    async def looked(times=2):
        nonlocal state
        caplog.clear()
        for _ in range(times):
            state = await watching.look(supply, state)
        return lines(caplog)

    assert await looked() == []
    supply.spent = Decimal(8)
    ((level, record),) = await looked()
    assert level == logging.WARNING
    assert record == {
        "event": "allowance_low",
        "status": "active",
        "available": "2",
        "warn_below": "2",
        "currency": "usd",
    }
    supply.spent, supply.status = Decimal(10), "exhausted"
    ((_, record),) = await looked()
    assert (record["event"], record["status"]) == ("allowance_low", "exhausted")
    supply.status = "active"
    await supply.add(Decimal(50), "op")
    ((level, record),) = await looked()
    assert (level, record["event"]) == (logging.INFO, "allowance_enough")


async def test_a_paused_allowance_is_a_shortage_whatever_is_left(caplog):
    supply = FakeSupply("100", "0", "2")
    supply.status = "paused"
    await watching.look(supply)
    ((_, record),) = lines(caplog)
    assert (record["event"], record["status"], record["available"]) == (
        "allowance_low",
        "paused",
        "100",
    )


async def test_an_unreadable_allowance_is_logged_once_and_the_watch_goes_on(caplog, monkeypatch):
    monkeypatch.setattr(watching, "EVERY_SECONDS", 0)
    supply, asked = FakeSupply("10", "9", "2"), asyncio.Event()
    real, calls = supply.allowance, 0

    async def allowance():
        nonlocal calls
        calls += 1
        if calls < 4:
            raise SupplyUnavailable("secret-host") if calls > 1 else RuntimeError("secret-host")
        if calls > 5:
            asked.set()
        return await real()

    supply.allowance = allowance
    task = asyncio.create_task(watching.watch(supply))
    await asyncio.wait_for(asked.wait(), 5)
    task.cancel()
    assert [record["event"] for _, record in lines(caplog)] == [
        "allowance_unreadable",
        "allowance_low",
    ]
    assert "secret-host" not in caplog.text


async def test_the_running_gateway_watches_and_serves_its_allowance(tmp_path, caplog):
    async with books(tmp_path) as office:
        office.allocation.spent = Decimal(4)

        async def factory(_):
            return office.engine

        app = create_app(
            settings=Settings(backend="livepeer", accounting_db=office.ledger.path, admin_port=0),
            engine_factory=factory,
            livepeer_settings=office.settings,
        )
        async with app.router.lifespan_context(app):
            headers = {"Authorization": "Bearer " + office.admin}
            base = f"http://127.0.0.1:{app.state.admin_port}"
            async with httpx2.AsyncClient(base_url=base, headers=headers) as http:
                assert (await http.get(URL)).json()["low"] is True
                body = {"amount": "2.5", "operation_id": "op"}
                assert (await http.post(ADD, json=body)).is_success
                assert (await http.get(URL)).json()["available"] == "3.500000000"
        ((_, record),) = lines(caplog)
        assert record["event"] == "allowance_low"


async def test_the_fake_gateway_has_an_allowance_to_try_the_pages_with(tmp_path):
    office = Office(tmp_path)
    app = create_app(settings=Settings(accounting_db=office.ledger.path, admin_port=0))
    async with app.router.lifespan_context(app):
        headers = {"Authorization": "Bearer " + office.admin}
        base = f"http://127.0.0.1:{app.state.admin_port}"
        async with httpx2.AsyncClient(base_url=base, headers=headers) as http:
            for operation, status in (("a", 200), ("a", 200), ("b", 200)):
                body = {"amount": "5", "operation_id": operation}
                assert (await http.post(ADD, json=body)).status_code == status
            body = {"amount": "6", "operation_id": "a"}
            assert (await http.post(ADD, json=body)).status_code == 409
            found = (await http.get(URL)).json()
            assert (found["granted"], found["available"]) == ("110", "97.5")
            (model,) = (await http.get("/admin/runners")).json()["data"]
            assert model["model"] == "fake-model" and model["runners"][0]["free"] == 3


# --- The setting ---


@pytest.mark.parametrize(
    ("given", "expected"), [(None, "2"), ("", "2"), ("0", "0"), ("7.5", "7.5")]
)
def test_the_warning_is_a_fifth_of_the_allotment_unless_it_is_set(given, expected):
    env = {"GATEWAY_ALLOTMENT_USD": "10"}
    if given is not None:
        env["GATEWAY_ALLOWANCE_WARNING_USD"] = given
    settings = load_livepeer_settings(Settings(backend="livepeer"), env)
    assert settings.warn_below == Decimal(expected)


@pytest.mark.parametrize("given", ["-1", "lots", "NaN"])
def test_a_warning_that_is_no_amount_stops_the_start(given):
    with pytest.raises(ValueError, match="allowance warning"):
        load_livepeer_settings(
            Settings(backend="livepeer"), {"GATEWAY_ALLOWANCE_WARNING_USD": given}
        )
