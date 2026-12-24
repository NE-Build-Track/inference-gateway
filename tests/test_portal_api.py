"""What the portal's key may do, users' addresses, and who is named in the change log."""

import json
import sqlite3
import time
from contextlib import closing
from decimal import Decimal

import pytest
from test_admin_api import CHAT, Office, routes

from inference_gateway.adapters.admin_api import create_admin_app
from inference_gateway.adapters.ledger import SCHEMA, STEPS, SQLiteLedger
from inference_gateway.adapters.portal_api import MOST_KEYS
from inference_gateway.app import create_app
from inference_gateway.cli import main
from inference_gateway.config import Settings
from inference_gateway.core.accounting import Conflict, Price, email_address
from inference_gateway.core.supply import Found, FoundRunner, ModelSupply
from inference_gateway.testing import FakeSupply

PARTS = ("", "/balance", "/credits", "/keys", "/requests", "/usage", "/costs", "/totals")


class Portal(Office):
    def __init__(self, tmp_path):
        super().__init__(tmp_path)
        self.portal_id, self.portal = self.key(self.operator, "portal")
        self.ledger.update_user(self.customer, email="ann@example.com")
        self.other = self.ledger.create_user("Bob", email="bob@example.com")
        self.other_key, self.other_secret = self.key(self.other, "inference")
        self.path = f"/portal/users/{self.customer}"


@pytest.fixture
def office(tmp_path):
    return Portal(tmp_path)


async def test_the_portal_key_opens_only_the_portals_routes(office):
    private = create_admin_app(office.ledger)
    found = routes(private)
    assert len([p for _, p in found if p.startswith("/portal/")]) == 14
    async with office.client(office.portal, private) as c:
        for method, path in found:
            if not path.startswith("/portal/"):
                assert (await c.request(method, path)).status_code == 403, (method, path)
        for method, path in found:  # Nor do a customer's own keys open the portal's.
            if path.startswith("/portal/"):
                theirs = {"Authorization": "Bearer " + office.theirs}
                assert (await c.request(method, path, headers=theirs)).status_code == 403, path
    public = create_app(settings=Settings(accounting_db=office.ledger.path))
    async with office.client(office.portal, public) as c:
        assert (await c.post("/v1/chat/completions", json=CHAT)).status_code == 403
        assert (await c.get("/v1/organization/costs?start_time=1")).status_code == 403
        assert (await c.get(office.path)).status_code == 404
    assert office.log == []


async def test_a_customer_is_found_by_exact_address(office):
    async with office.client(office.portal) as c:
        found = await c.post("/portal/users/find", json={"email": " Ann@Example.com "})
        assert found.json() == {
            "id": office.customer,
            "name": "Customer",
            "email": "ann@example.com",
            "billing": "prepaid",
            "currency": "usd",
        }
        assert found.headers["cache-control"] == "no-store"
        assert (await c.get(office.path)).json() == found.json()
        for address in ("ann@example.co", "example.com@ann.com"):
            missing = await c.post("/portal/users/find", json={"email": address})
            assert missing.status_code == 404
        # Someone without an address isn't found by leaving it out.
        for body in ({"email": ""}, {"email": None}, {}, {"email": "%"}):
            assert (await c.post("/portal/users/find", json=body)).status_code == 400


async def test_one_customer_cannot_reach_anothers_keys(office):
    async with office.client(office.portal) as c:
        for action in ("rotate", "revoke"):
            answer = await c.post(f"{office.path}/keys/{office.other_key}/{action}")
            assert answer.status_code == 404
        listed = (await c.get(office.path + "/keys")).json()["data"]
        assert office.other_key not in str(listed) and len(listed) == 1
    assert office.ledger.authenticate(office.other_secret) and office.log == []


async def test_a_customers_keys_are_made_replaced_and_ended(office):
    async with office.client(office.portal) as c:
        body = {"name": "laptop", "scopes": ["inference", "reports"]}
        made = (await c.post(office.path + "/keys", json=body)).json()
        listed = (await c.get(office.path + "/keys")).json()["data"]
        (key,) = [k for k in listed if k["id"] == made["key_id"]]
        assert (key["name"], key["scopes"], key["revoked"]) == ("laptop", body["scopes"], False)
        assert made["secret"] not in str(listed) and "digest" not in str(listed)
        path = f"{office.path}/keys/{made['key_id']}"
        new = await c.post(path + "/rotate")
        assert new.status_code == 201 and office.ledger.authenticate(made["secret"]) is None
        assert (await c.post(path + "/rotate")).status_code == 404  # It has ended.
        ended = await c.post(f"{office.path}/keys/{new.json()['key_id']}/revoke")
        assert ended.json() == {"ok": True}
        assert office.ledger.authenticate(new.json()["secret"]) is None
    changes = reversed(office.ledger.changes())
    assert [(c["actor"], c["action"], c["detail"]["user_id"], c["staff"]) for c in changes] == [
        (office.portal_id, action, office.customer, None)
        for action in ("key.create", "key.rotate", "key.revoke")
    ]


async def test_the_portal_cannot_make_or_touch_a_key_that_does_more(office):
    strong = [office.key(office.customer, scope) for scope in ("admin", "portal")]
    strong.append(office.key(office.customer, "inference", "admin"))
    async with office.client(office.portal) as c:
        for scopes in (["admin"], ["portal"], ["inference", "admin"], []):
            answer = await c.post(office.path + "/keys", json={"scopes": scopes})
            assert answer.status_code == 400, scopes
        answer = await c.get(office.path + "/keys")
        assert len(answer.json()["data"]) == 1
        for key_id, secret in strong:
            assert key_id not in answer.text
            for action in ("rotate", "revoke"):
                assert (await c.post(f"{office.path}/keys/{key_id}/{action}")).status_code == 404
            assert office.ledger.authenticate(secret)


async def test_a_customer_can_have_only_so_many_working_keys(office):
    async with office.client(office.portal) as c:
        answers = [await c.post(office.path + "/keys", json={}) for _ in range(MOST_KEYS)]
        assert [a.status_code for a in answers] == [201] * (MOST_KEYS - 1) + [409]
        first = f"{office.path}/keys/{answers[0].json()['key_id']}"
        assert (await c.post(first + "/rotate")).status_code == 201  # Replacing adds none.
        second = f"{office.path}/keys/{answers[1].json()['key_id']}"
        await c.post(second + "/revoke")
        assert (await c.post(office.path + "/keys", json={})).status_code == 201


async def test_a_disabled_customer_does_not_exist_for_the_portal(office):
    office.ledger.update_user(office.customer, disabled=True)
    window = {"start_time": int(time.time()) - 60}
    async with office.client(office.portal) as c:
        found = await c.post("/portal/users/find", json={"email": "ann@example.com"})
        assert found.status_code == 404
        (key,) = office.ledger.keys(office.customer)
        for method, path in routes(create_admin_app(office.ledger)):
            if path.startswith("/portal/users/user_id"):
                real = path.replace("/user_id", "/" + office.customer).replace("key_id", key["id"])
                body = {} if method == "POST" else None
                answer = await c.request(method, real, params=window, json=body)
                assert answer.status_code == 404, (method, path)
    assert office.log == []


async def test_a_customer_sees_their_usage_and_no_costs_or_notes(office):
    office.ledger.credit(office.customer, Decimal(5), "a private note", "op-secret")
    office.ledger.credit(office.other, Decimal(7), "x", "op-2")
    app = create_app(settings=Settings(accounting_db=office.ledger.path))
    async with app.router.lifespan_context(app):
        for key in (office.theirs, office.other_secret, office.other_secret):
            async with office.client(key, app) as public:
                assert (await public.post("/v1/chat/completions", json=CHAT)).status_code == 200
    window = {"start_time": int(time.time()) - 60}
    (mine,) = office.ledger.rows(office.ledger.authenticate(office.theirs), 0, time.time() + 1)
    office.ledger.adjustment(mine["id"], Decimal("-0.000001"), "a private note", "op-secret")
    async with office.client(office.portal) as c:
        # Asking for the other customer's rows inside this one's gives nothing.
        aside = {**window, "user_ids": office.other}
        assert (await c.get(office.path + "/requests", params=aside)).json()["data"] == []
        (row,) = (await c.get(office.path + "/requests", params=window)).json()["data"]
        assert (row["id"], row["model"], row["outcome"]) == (mine["id"], "fake-model", "succeeded")
        charged = Decimal(row["retail_amount"])
        assert 0 < charged < Decimal(mine["retail_amount"])
        grouped = {**window, "group_by": "model"}
        (day,) = (await c.get(office.path + "/costs", params=grouped)).json()["data"]
        assert [(r["model"], Decimal(r["amount"])) for r in day["results"]] == [
            ("fake-model", charged)
        ]
        (day,) = (await c.get(office.path + "/usage", params=grouped)).json()["data"]
        assert day["results"][0]["num_model_requests"] == 1
        for by, name in (("model", "fake-model"), ("day", None)):
            added = (await c.get(office.path + "/totals", params={**window, "by": by})).json()
            (part,) = added["data"]
            assert part["model"] == name and part["requests"] == added["total"]["requests"] == 1
            assert [Decimal(a["amount"]) for a in added["total"]["charges"]] == [charged]
        others = await c.get(office.path + "/totals", params={**window, "by": "user"})
        assert others.status_code == 400
        balance = (await c.get(office.path + "/balance")).json()
        assert Decimal(balance["available"]) == 5 - charged
        (credit,) = (await c.get(office.path + "/credits")).json()["data"]
        assert credit.keys() == {"amount", "currency", "created"} and Decimal(credit["amount"]) == 5
        # An admin key is shown the same view of a customer, not its own.
        async with office.client(app=create_admin_app(office.ledger)) as admin:
            same = await admin.get(office.path + "/requests", params=window)
            assert same.json()["data"] == [row]
        for part in PARTS:
            text = (await c.get(office.path + part, params=window)).text
            for secret in ("private note", "op-secret", "wholesale", "margin", "backend", "job_id"):
                assert secret not in text, (part, secret)


async def test_an_answer_that_cannot_be_built_does_not_say_what_was_in_it(office, monkeypatch):
    kept = {**office.ledger.customer(office.customer), "billing": "a private note"}
    monkeypatch.setattr(office.ledger, "customer", lambda *_, **__: kept)
    async with office.client(office.portal) as c:
        answer = await c.get(office.path)
    assert answer.status_code == 500 and "private note" not in answer.text


def runner(*endpoints):
    return FoundRunner("https://runner.example", endpoints, 1, 0, None, None)


async def test_a_model_is_listed_with_what_it_can_be_used_for_now(office):
    ledger, supply = office.ledger, FakeSupply()
    ledger.set_price(Price.by_character("c1", "say", "usd", Decimal(15)))
    ledger.set_price(Price.by_minute("m1", "voice", "usd", Decimal("0.08")))
    ledger.set_price(Price("t1", "alone", "usd", Decimal(1), Decimal(1)))
    ledger.set_price(Price("t2", "gone", "usd", Decimal(1), Decimal(1)))
    ledger.retire_price("t2")
    models = (
        # One runner is busy, and another route sells the same model.
        ModelSupply("fake-model", "a", "native", (runner("responses"), runner("messages"))),
        ModelSupply("fake-model", "b", "native", (runner("chat_completions", "responses"),)),
        # It has a price for characters, and none for tokens or minutes.
        ModelSupply("say", "c", "native", (runner("chat_completions", "speech", "realtime"),)),
        ModelSupply("voice", "d", "realtime", (runner("realtime", "transcriptions"),)),
        ModelSupply("gone", "e", "native", (runner("messages"),)),
        ModelSupply("not-for-sale", "f", "native", (runner("messages"),)),
    )
    supply.found = lambda: Found(True, 1.0, models)
    async with office.client(office.portal, create_admin_app(ledger, None, supply)) as c:
        listed = (await c.get("/portal/models")).json()["data"]
    assert {row["model"]: row["endpoints"] for row in listed} == {
        "fake-model": ["chat_completions", "messages", "responses"],
        "say": ["speech"],
        "voice": ["realtime", "transcriptions"],
        "alone": [],
    }
    async with office.client(office.portal) as c:  # A gateway without a network behind it.
        assert (await c.get("/portal/models")).status_code == 503


def for_customer(user):
    return {"X-Gateway-Customer": user}


CALLS = [
    ("/v1/chat/completions", CHAT),
    ("/v1/responses", {"model": "fake-model", "input": "hi"}),
    ("/v1/messages", {**CHAT, "max_tokens": 9}),
]


@pytest.mark.parametrize(
    "path,body,header",
    [*((*call, "authorization") for call in CALLS), (*CALLS[2], "x-api-key")],
)
async def test_the_portal_calls_a_model_for_a_customer_who_pays(office, path, body, header):
    office.ledger.credit(office.customer, Decimal(1), "opening", "op-1")
    public = create_app(settings=Settings(accounting_db=office.ledger.path))
    headers = {"anthropic-version": "2023-06-01", **for_customer(office.customer)}
    if header == "x-api-key":
        headers |= {"authorization": "", header: office.portal}
    async with office.client(office.portal, public) as c, public.router.lifespan_context(public):
        answer = await c.post(path, json=body, headers=headers)
        assert answer.status_code == 200
    operator = office.ledger.authenticate(office.admin)
    (row,) = office.ledger.rows(operator, 0, time.time() + 1)
    assert (row["user_id"], row["key_id"]) == (office.customer, office.portal_id)
    assert row["id"] == answer.headers["x-request-id"]
    charged = Decimal(row["retail_amount"])
    assert charged > 0
    assert Decimal(office.ledger.balance(office.customer)["balance"]) == 1 - charged


async def test_only_the_portals_key_calls_for_a_customer(office):
    ledger = office.ledger
    for user, operation in ((office.customer, "op-1"), (office.other, "op-2")):
        ledger.credit(user, Decimal(1), "opening", operation)
    gone = ledger.create_user("Gone")
    ledger.disable_user(gone)
    public = create_app(settings=Settings(accounting_db=ledger.path))
    refused = [
        (office.theirs, office.customer, 403),  # Not even for themselves.
        (office.theirs, office.other, 403),
        (office.admin, office.customer, 403),
        (office.portal, "nobody", 404),
        (office.portal, "", 404),
        (office.portal, gone, 404),
        ("wrong", office.customer, 401),
    ]
    async with office.client(app=public) as c:
        for key, user, status in refused:
            headers = {"Authorization": f"Bearer {key}", **for_customer(user)}
            for path, body in CALLS:
                answer = await c.post(path, json=body, headers=headers)
                assert answer.status_code == status, (path, status, user)
            assert (await c.get("/v1/models", headers=headers)).status_code == status
        # The portal's key has no money of its own to spend.
        headers = {"Authorization": f"Bearer {office.portal}"}
        assert (await c.post(CALLS[0][0], json=CHAT, headers=headers)).status_code == 403
        listed = await c.get("/v1/models", headers=headers | for_customer(office.customer))
        assert [m["id"] for m in listed.json()["data"]] == ["fake-model"]
    assert ledger.rows(ledger.authenticate(office.admin), 0, time.time() + 1) == []
    with_shared_key = create_app(settings=Settings(api_key="shared"))
    async with office.client("shared", with_shared_key) as c:
        answer = await c.post(CALLS[0][0], json=CHAT, headers=for_customer(office.customer))
        assert answer.status_code == 403


async def test_a_customer_without_money_is_refused_whoever_owns_the_portals_key(office):
    public = create_app(settings=Settings(accounting_db=office.ledger.path))
    async with office.client(office.portal, public) as c:
        answer = await c.post(CALLS[0][0], json=CHAT, headers=for_customer(office.customer))
    assert answer.status_code == 429
    assert answer.json()["error"]["code"] == "credit_balance_exhausted"


async def test_the_price_list_holds_only_what_is_for_sale(office):
    ledger = office.ledger
    ledger.set_price(Price("v2", "fake-model", "usd", Decimal("1E+1"), Decimal(20), Decimal(1)))
    ledger.set_price(Price.by_minute("m1", "voice", "usd", Decimal("0.08")))
    ledger.set_price(Price.by_image("i1", "draw", "usd", Decimal("0.04")))
    ledger.set_price(Price.by_character("c1", "say", "usd", Decimal(15)))
    ledger.set_price(Price("gone", "old", "usd", Decimal(1), Decimal(1)))
    ledger.retire_price("gone")
    async with office.client(office.portal) as c:
        listed = (await c.get("/portal/prices")).json()["data"]
    given = [{k: v for k, v in p.items() if v is not None and k != "currency"} for p in listed]
    assert given == [
        {"model": "draw", "unit": "image", "per_image": "0.04"},
        {
            "model": "fake-model",
            "unit": "token",
            "input_per_million": "10",
            "cached_input_per_million": "1",
            "output_per_million": "20",
        },
        {"model": "say", "unit": "character", "per_million_characters": "15"},
        {"model": "voice", "unit": "minute", "per_minute": "0.08"},
    ]


@pytest.mark.parametrize(
    "wrong",
    [
        "",
        "ann",
        "ann@localhost",
        "a b@example.com",
        "ann@example.com\r\nBcc: x@example.com",
        "ann@example.com,bob@example.com",
        "Ann <ann@example.com>",
        "\u212aim@example.com",  # The Kelvin sign, whose lower case is an ordinary k.
        "a" * 250 + "@example.com",
    ],
)
def test_what_is_not_one_plain_address_is_refused(wrong):
    with pytest.raises(ValueError):
        email_address(wrong)


async def test_an_address_belongs_to_one_user(office):
    async with office.client() as c:
        body = {"name": "Carol", "email": "Carol+ai@Example.com"}
        carol = (await c.post("/admin/users", json=body)).json()
        assert carol["email"] == "carol+ai@example.com"
        path = "/admin/users/" + carol["id"]
        assert (await c.post("/admin/users", json=body)).status_code == 409
        assert (await c.patch(path, json={"email": "ANN@example.com"})).status_code == 409
        assert (await c.patch(path, json={"email": "nonsense"})).status_code == 400
        assert (await c.patch(path, json={"name": "Carol B"})).json()["email"] == carol["email"]
        moved = await c.patch(path, json={"email": "c@example.com", "disabled": False})
        assert moved.json()["email"] == "c@example.com"
        assert (await c.patch(path, json={"email": None})).json()["email"] is None
        # A free address, and any number of users without one.
        assert (await c.post("/admin/users", json=body)).status_code == 201
        assert (await c.post("/admin/users", json={"name": "No address"})).status_code == 201
    details = [c["detail"] for c in office.ledger.changes() if c["action"] == "user.change"]
    assert details == [{"email": "removed"}, {"disabled": False, "email": "changed"}, {}]
    assert "example.com" not in str(office.ledger.changes())


async def test_the_member_of_staff_is_in_the_change_log(office):
    async with office.client() as c:
        path = f"/admin/users/{office.customer}/credits"
        credit = {"amount": "1", "reason": "x", "operation_id": "o1"}
        for staff, status in (("Zoe@Example.com", 200), ("not an address", 400)):
            answer = await c.post(
                path,
                json={**credit, "operation_id": f"o{status}"},
                headers={"X-Staff-Email": staff},
            )
            assert answer.status_code == status
        await c.post("/admin/prices/v1/retire", headers={"X-Staff-Email": "zoe@example.com"})
        await c.post("/admin/users", json={"name": "By a script"})
        log = (await c.get("/admin/audit")).json()["data"]
    assert [(entry["action"], entry["staff"]) for entry in log] == [
        ("user.create", None),
        ("price.retire", "zoe@example.com"),
        ("credit.add", "zoe@example.com"),
    ]


async def test_users_are_searched_and_paged_by_name(office):
    names = ["Élodie", "adam", "Adam", "adam", "100% Co", "Zoe_1"]
    ids = [office.ledger.create_user(n, email=f"u{i}@x.org") for i, n in enumerate(names)]
    async with office.client() as c:

        async def page(**query):
            body = (await c.get("/admin/users", params=query)).json()
            return body["data"], body["has_more"]

        seen, after = [], {}
        while True:
            found, more = await page(limit=2, **after)
            seen += found
            if not more:
                break
            after = {"after": found[-1]["id"]}
        everyone, more = await page()
        assert seen == everyone and not more and len(seen) == len(names) + 3
        folded = [u["name"].casefold() for u in seen]
        assert folded == sorted(folded)
        for text, expected in (
            ("ADAM", ids[1:4]),
            ("élodie", ids[:1]),
            ("U5@X", ids[5:]),
            ("%", ids[4:5]),
            ("_", ids[5:]),
            (ids[2], [ids[2]]),
            ("nobody", []),
        ):
            assert {u["id"] for u in (await page(search=text))[0]} == set(expected), text
        chosen, more = await page(user_ids=[ids[5], ids[0], ids[0], "nobody"])
        assert {u["id"] for u in chosen} == {ids[0], ids[5]} and not more
        assert [u["id"] for u in (await page(user_ids=ids, search="zoe"))[0]] == ids[5:]
        assert (await page(user_ids=ids, limit=6)) == (
            [u for u in everyone if u["id"] in ids],
            False,
        )
        assert (await page(user_ids="nobody"))[0] == []
        for wrong in (
            {"limit": 0},
            {"limit": 1001},
            {"balance_below": "NaN"},
            {"user_ids": ["x"] * 1001},
        ):
            assert (await c.get("/admin/users", params=wrong)).status_code == 400
        assert (await c.get("/admin/users", params={"after": "none"})).status_code == 404


async def test_the_list_shows_who_is_running_low(office):
    ledger = office.ledger
    ledger.credit(office.customer, Decimal("4.999999999"), "x", "1")
    ledger.credit(office.other, Decimal(5), "x", "2")
    gone = ledger.create_user("Gone")
    ledger.update_user(gone, disabled=True)
    ledger.begin("req_1", ledger.authenticate(office.theirs), "fake-model", "fake", "openai")
    async with office.client() as c:
        low = (await c.get("/admin/users", params={"balance_below": "5"})).json()["data"]
        one = (await c.get(f"/admin/users/{office.customer}")).json()
    assert low == [one]
    assert (one["balance"], one["held"], one["available"]) == ("4.999999999", "0.05", "4.949999999")


def test_the_command_line_keeps_addresses(office, monkeypatch, capsys):
    def gateway(*args):
        monkeypatch.setattr("sys.argv", ["gateway", "--db", office.ledger.path, *args])
        main()
        return json.loads(capsys.readouterr().out)

    user = gateway("users", "create", "Dan", "--email", "Dan@example.com")["user_id"]
    assert office.ledger.user(user)["email"] == "dan@example.com"
    gateway("users", "email", user, "d@example.com")
    assert office.ledger.customer(email="d@example.com")["id"] == user
    gateway("users", "email", user)
    assert office.ledger.user(user)["email"] is None
    assert "example" not in str(office.ledger.changes())


def test_a_version_9_ledger_keeps_its_users_and_change_log(tmp_path):
    path = str(tmp_path / "retail.db")
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA + "".join(STEPS[n] for n in range(6, 10)))
        db.executescript("""
            INSERT INTO users(id,name) VALUES ('usr_a','Alice'),('usr_b','Bob');
            INSERT INTO audit(created,actor,action,detail) VALUES (1,'cli','user.create','{}');
            PRAGMA user_version=9;""")
    ledger = SQLiteLedger(path)
    assert [(u["name"], u["email"]) for u in ledger.users()] == [("Alice", None), ("Bob", None)]
    assert [(c["actor"], c["staff"]) for c in ledger.changes()] == [("cli", None)]
    ledger.update_user("usr_a", email="a@example.com")
    with pytest.raises(Conflict):
        ledger.update_user("usr_b", email="a@example.com")
