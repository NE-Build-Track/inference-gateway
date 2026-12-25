"""The admin API: who may call it, what it changes, and where it can be reached."""

import json
import socket
import sqlite3
import time
from contextlib import asynccontextmanager
from decimal import Decimal

import httpx2
import pytest
from openai import AsyncOpenAI
from pydantic import TypeAdapter
from starlette.routing import Match

from inference_gateway.adapters.admin_api import create_admin_app
from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.app import create_app
from inference_gateway.cli import main
from inference_gateway.config import Settings
from inference_gateway.core.accounting import Price
from inference_gateway.runtime import load_settings

PRIVATE = "Inference gateway admin API"
CHAT = {"model": "fake-model", "messages": [{"role": "user", "content": "hi"}]}


class Office:
    def __init__(self, tmp_path):
        self.answered = set()  # The private operations that gave an answer.
        self.ledger = SQLiteLedger(str(tmp_path / "retail.db"))
        self.ledger.set_price(Price("v1", "fake-model", "usd", Decimal(1), Decimal(2)))
        self.operator = self.ledger.create_user("Operator", "unlimited")
        self.key_id, self.admin = self.key(self.operator, "admin")
        self.customer = self.ledger.create_user("Customer")
        _, self.theirs = self.key(self.customer, "inference", "reports")

    def key(self, user, *scopes):
        return self.ledger.create_key(user, "k", frozenset(scopes))

    @asynccontextmanager
    async def client(self, key=None, app=None):
        app = app or create_admin_app(self.ledger)
        transport = httpx2.ASGITransport(app=app)

        async def as_described(response):
            """Every private answer in these tests has exactly the fields its description gives."""
            if app.title != PRIVATE or not response.is_success:
                return
            request = response.request
            scope = {"type": "http", "method": request.method, "path": request.url.path}
            (route,) = [r for r in app.routes if r.matches(scope)[0] == Match.FULL]
            content = await response.aread()
            TypeAdapter(route.response_model).validate_json(content, strict=True, extra="forbid")
            self.answered.add(route.name)

        headers = {"Authorization": f"Bearer {key or self.admin}"}
        async with httpx2.AsyncClient(
            transport=transport,
            base_url="http://t",
            headers=headers,
            event_hooks={"response": [as_described]},
        ) as c:
            yield c

    @property
    def log(self):
        return [(c["actor"], c["action"], c["target"]) for c in reversed(self.ledger.changes())]


@pytest.fixture
def office(tmp_path):
    return Office(tmp_path)


def routes(app):
    return [
        (method, route.path.replace("{", "").replace("}", ""))
        for route in app.routes
        for method in route.methods - {"HEAD"}
    ]


async def test_every_route_needs_an_admin_key_and_none_is_public(office):
    public = create_app(settings=Settings(accounting_db=office.ledger.path))
    private = create_admin_app(office.ledger)
    assert len(routes(private)) > 20
    async with office.client(app=private) as c, office.client(app=public) as outside:
        for method, path in routes(private):
            for key, status in (("wrong", 401), (office.theirs, 403)):
                refused = await c.request(method, path, headers={"Authorization": "Bearer " + key})
                assert refused.status_code == status, (method, path)
            assert (await c.request(method, path, headers={"Authorization": ""})).status_code == 401
            assert (await outside.request(method, path)).status_code == 404, (method, path)
    assert office.log == []


async def test_a_customer_is_set_up_topped_up_and_served(office):
    async with office.client() as c:
        created = await c.post("/admin/users", json={"name": "Alice"})
        assert created.status_code == 201 and created.headers["cache-control"] == "no-store"
        user = created.json()
        assert (user["billing"], user["disabled"], user["balance"]) == ("prepaid", False, "0")
        path = f"/admin/users/{user['id']}"
        issued = (await c.post(path + "/keys", json={"scopes": ["inference", "reports"]})).json()
        listed = (await c.get(path + "/keys")).json()["data"]
        assert [k["id"] for k in listed] == [issued["key_id"]]
        assert issued["secret"] not in str(listed) and "digest" not in listed[0]
        credit = {"amount": "10", "reason": "card", "operation_id": "op-1"}
        for _ in range(2):
            topped = await c.post(path + "/credits", json=credit)
            assert Decimal(topped.json()["available"]) == 10
        clash = await c.post(path + "/credits", json={**credit, "amount": "11"})
        assert clash.status_code == 409
        assert len((await c.get(path + "/credits")).json()["data"]) == 1

        app = create_app(settings=Settings(accounting_db=office.ledger.path))
        async with office.client(issued["secret"], app) as public:
            assert (await public.post("/v1/chat/completions", json=CHAT)).status_code == 200
            sdk = AsyncOpenAI(
                api_key="unused",
                admin_api_key=issued["secret"],
                base_url="http://t/v1",
                http_client=public,
            )
            costs = await sdk.admin.organization.usage.costs(start_time=int(time.time()) - 60)
            assert costs.data[0].results[0].amount.value > 0

            window = {"start_time": int(time.time()) - 60}
            (row,) = (await c.get("/admin/requests", params=window)).json()["data"]
            assert row["user_id"] == user["id"] and row["wholesale_status"]
            refund = {"amount": "-0.000001", "reason": "sorry", "operation_id": "fix-1"}
            one = "/admin/requests/" + row["id"]
            fixed = await c.post(one + "/adjustments", json=refund)
            assert len(fixed.json()["entries"]) == 2 == len((await c.get(one)).json()["entries"])
            assert (await c.post(one + "/reconcile")).status_code == 200

            assert (await c.patch(path, json={"disabled": True})).json()["disabled"] is True
            assert (await public.post("/v1/chat/completions", json=CHAT)).status_code == 401
            await c.patch(path, json={"disabled": False, "name": "Alice B"})
            assert (await public.post("/v1/chat/completions", json=CHAT)).status_code == 200
            again = (await c.post(f"/admin/keys/{issued['key_id']}/rotate")).json()
            assert (await public.post("/v1/chat/completions", json=CHAT)).status_code == 401
            assert (await c.post(f"/admin/keys/{again['key_id']}/revoke")).json() == {"ok": True}
    me = office.key_id
    assert office.log == [
        (me, "user.create", user["id"]),
        (me, "key.create", issued["key_id"]),
        (me, "credit.add", user["id"]),  # Once: the repeat changed nothing, and the clash failed.
        (me, "request.adjust", row["id"]),
        (me, "request.reconcile", row["id"]),
        (me, "user.change", user["id"]),
        (me, "user.change", user["id"]),
        (me, "key.rotate", issued["key_id"]),
        (me, "key.revoke", again["key_id"]),
    ]
    kept = str(office.ledger.changes())
    assert "Alice" not in kept and issued["secret"] not in kept and again["secret"] not in kept


async def test_prices_are_set_and_retired(office):
    async with office.client() as c:
        token = {"input_per_million": "1.50", "output_per_million": "3", "hold": "0.2"}
        body = {"model": "fake-model", "version": "v2", **token}
        assert (await c.post("/admin/prices", json=body)).json()["input_per_million"] == "1.50"
        assert (await c.post("/admin/prices", json=body)).status_code == 409
        for wrong in (
            {"model": "m", "version": "x"},
            {**body, "version": "x", "per_minute": "1"},
            {**body, "version": "x", "input_per_million": "-1"},
            {**body, "version": "x", "surprise": 1},
        ):
            assert (await c.post("/admin/prices", json=wrong)).status_code == 400
        voice = {"model": "voice", "version": "m1", "per_minute": "0.08"}
        assert (await c.post("/admin/prices", json=voice)).json()["unit"] == "minute"
        assert (await c.post("/admin/prices/v2/retire")).status_code == 200
        listed = (await c.get("/admin/prices")).json()["data"]
        assert {p["version"]: p["active"] for p in listed} == {"v1": False, "v2": False, "m1": True}


async def test_mistakes_are_named_without_repeating_them(office):
    async with office.client() as c:
        for method, path, body, status in (
            ("GET", "/admin/users/none", None, 404),
            ("GET", "/admin/users/none/balance", None, 404),
            ("GET", "/admin/users/none/keys", None, 404),
            ("PATCH", "/admin/users/none", {"disabled": True}, 404),
            ("PATCH", f"/admin/users/{office.customer}", {}, 400),
            ("POST", "/admin/users/none/keys", {}, 404),
            ("POST", "/admin/keys/none/rotate", None, 404),
            ("POST", "/admin/prices/none/retire", None, 404),
            ("GET", "/admin/requests/none", None, 404),
            ("POST", "/admin/requests/none/reconcile", None, 404),
        ):
            answer = await c.request(method, path, json=body)
            assert answer.status_code == status, (method, path, answer.text)
            assert answer.json()["error"]["message"]
        secret = {"name": "x", "billing": "my-secret-value"}
        answer = await c.post("/admin/users", json=secret)
        assert answer.status_code == 400 and "billing" in answer.text
        assert "my-secret-value" not in answer.text
    assert office.log == []


async def test_the_change_log_pages_and_cannot_be_edited(office):
    async with office.client() as c:
        for name in "abc":
            await c.post("/admin/users", json={"name": name})
        first = (await c.get("/admin/audit", params={"limit": 2})).json()["data"]
        rest = (await c.get("/admin/audit", params={"before": first[-1]["id"]})).json()["data"]
        assert len(first) == 2 and len(rest) == 1 and first[0]["id"] > rest[0]["id"]
        assert "/admin/users" in (await c.get("/admin/openapi.json")).json()["paths"]
    for change in ("UPDATE audit SET actor='x'", "DELETE FROM audit"):
        with pytest.raises(sqlite3.IntegrityError), office.ledger.connection() as db:
            db.execute(change)


def test_the_command_line_logs_what_it_changes(office, monkeypatch, capsys):
    def gateway(*args):
        monkeypatch.setattr("sys.argv", ["gateway", "--db", office.ledger.path, *args])
        main()
        return json.loads(capsys.readouterr().out)

    user = gateway("users", "create", "Carol")["user_id"]
    gateway("users", "list")
    key = gateway("keys", "create", user)
    credit = ("credits", "add", user, "5", "--reason", "cash", "--operation-id", "c1")
    gateway(*credit)
    gateway(*credit)
    gateway("keys", "revoke", key["key_id"])
    gateway("prices", "retire", "v1")
    gateway("users", "disable", user)
    assert office.log == [
        ("cli", "user.create", user),
        ("cli", "key.create", key["key_id"]),
        ("cli", "credit.add", user),
        ("cli", "key.revoke", key["key_id"]),
        ("cli", "price.retire", "v1"),
        ("cli", "user.change", user),
    ]


async def test_the_private_port_opens_and_closes_with_the_gateway(office):
    app = create_app(settings=Settings(accounting_db=office.ledger.path, admin_port=0))
    headers = {"Authorization": "Bearer " + office.admin}
    async with app.router.lifespan_context(app):
        url = f"http://127.0.0.1:{app.state.admin_port}"
        async with httpx2.AsyncClient(base_url=url, headers=headers) as c:
            assert (await c.get("/admin/users")).status_code == 200
            assert (await c.post("/v1/chat/completions", json=CHAT)).status_code == 404
    async with httpx2.AsyncClient(base_url=url) as c:
        with pytest.raises(httpx2.ConnectError):
            await c.get("/admin/users")


async def test_a_taken_port_stops_the_start(office):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        settings = Settings(accounting_db=office.ledger.path, admin_port=taken.getsockname()[1])
        app = create_app(settings=settings)
        with pytest.raises(OSError):
            async with app.router.lifespan_context(app):
                pass


def test_the_port_is_closed_unless_configured(tmp_path):
    db = {"GATEWAY_ACCOUNTING_DB": str(tmp_path / "x.db")}
    assert load_settings(db).admin_port is None
    opened = load_settings({**db, "GATEWAY_ADMIN_PORT": "8001"})
    assert (opened.admin_port, opened.admin_host) == (8001, "127.0.0.1")
    for wrong in ({"GATEWAY_ADMIN_PORT": "8001"}, {**db, "GATEWAY_ADMIN_PORT": "70000"}):
        with pytest.raises(ValueError):
            load_settings(wrong)
