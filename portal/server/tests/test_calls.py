"""What a signed-in person can reach: the listed calls, and only as themselves."""

import asyncio
import json
import time
from decimal import Decimal

import httpx2
import pytest
from inference_gateway.adapters.admin_api import create_admin_app

from inference_portal.app import create_app
from inference_portal.calls import CALLS
from inference_portal.gateway import Gateway, UnknownId

SINCE = {"start_time": int(time.time()) - 3600}


@pytest.mark.parametrize("kind", ["staff", "customer"])
def test_every_listed_call_is_one_the_gateway_has(office, kind):
    has = {
        (method.upper(), path)
        for path, operations in create_admin_app(office.ledger).openapi()["paths"].items()
        for method in operations
    }
    listed = {(call.method, call.gateway) for call in CALLS[kind]}
    assert listed <= has and len(listed) == len(CALLS[kind])


@pytest.mark.parametrize("kind", ["staff", "customer"])
def test_nothing_private_is_answered_without_signing_in(portals, kind):
    browser = portals(kind).browser()
    for call in CALLS[kind]:
        answer = browser.request(call.method, call.path)
        assert answer.status_code == (200 if call.public else 401), call
    assert [c.path for c in CALLS[kind] if c.public] == ([] if kind == "staff" else ["/api/prices"])


def test_a_customer_sees_their_own_account(customers, office):
    office.buy(office.ann)
    browser = customers.signed_in(office.ann.email)
    balance = browser.get("/api/balance")
    assert Decimal(balance.json()["balance"]) < 5
    assert balance.headers["cache-control"] == "no-store"
    (row,) = browser.get("/api/requests", params=SINCE).json()["data"]
    assert row["key_id"] == office.ann.key_id
    query = [*SINCE.items(), ("group_by", "model"), ("group_by", "outcome")]
    (day,) = browser.get("/api/usage", params=query).json()["data"]
    assert (day["results"][0]["model"], day["results"][0]["outcome"]) == ("fake-model", "succeeded")
    total = browser.get("/api/totals", params=SINCE).json()["total"]
    (charge,) = total["charges"]
    assert total["requests"] == 1 and Decimal(charge["amount"]) == Decimal(row["retail_amount"])
    (credit,) = browser.get("/api/credits").json()["data"]
    assert Decimal(credit["amount"]) == 5
    everything = "".join(
        browser.get(
            c.path,
            params=SINCE if c.path[5:] in ("requests", "totals", "usage", "costs") else {},
        ).text
        for c in CALLS["customer"]
        if c.method == "GET"
    )
    for hidden in ("private note", "wholesale", "backend", office.bob.id, office.ann.secret):
        assert hidden not in everything


def test_only_customers_are_told_where_their_programs_connect(customers, staff, office):
    assert customers.browser().get("/api/connection").status_code == 401
    told = customers.signed_in(office.ann.email).get("/api/connection")
    assert told.json() == {"api_url": "https://api.example.com"}
    assert staff.signed_in("zoe@example.com").get("/api/connection").status_code == 404


def test_a_customer_manages_their_own_keys(customers, office):
    browser = customers.signed_in(office.ann.email)
    made = browser.post("/api/keys", json={"name": "laptop"})
    assert made.status_code == 201 and made.json()["secret"]
    assert office.ledger.authenticate(made.json()["secret"]).user_id == office.ann.id
    changed = browser.post(f"/api/keys/{made.json()['key_id']}/rotate")
    assert office.ledger.authenticate(made.json()["secret"]) is None
    assert browser.post(f"/api/keys/{changed.json()['key_id']}/revoke").json() == {"ok": True}
    assert len(browser.get("/api/keys").json()["data"]) == 3
    for scopes in (["admin"], ["portal"]):
        assert browser.post("/api/keys", json={"scopes": scopes}).status_code == 400


def test_a_customer_cannot_reach_another(customers, office):
    office.buy(office.bob)
    browser = customers.signed_in(office.ann.email)
    bob = office.bob
    for action in ("rotate", "revoke"):
        assert browser.post(f"/api/keys/{bob.key_id}/{action}").status_code == 404
    # Naming the other customer, in every way a call could be changed in the browser.
    asides = {**SINCE, "user_ids": bob.id, "user_id": bob.id}
    assert browser.get("/api/requests", params=asides).status_code in (200, 400)
    found = browser.get("/api/requests", params={**SINCE, "user_ids": bob.id})
    assert found.json()["data"] == []
    mine = browser.get("/api/balance").json()
    aside = browser.get("/api/balance", params={"user_id": bob.id}, headers={"X-User-Id": bob.id})
    assert aside.json() == mine
    for path in (
        f"/api/users/{bob.id}/balance",
        f"/api/portal/users/{bob.id}/balance",
        f"/portal/users/{bob.id}/balance",
        f"/api/../portal/users/{bob.id}/balance",
        f"/api/keys/..%2F..%2F{bob.id}%2Fkeys%2F{bob.key_id}/revoke",
        "/api/users",
        "/api/audit",
    ):
        for method in ("GET", "POST"):
            answer = browser.request(method, path)
            assert bob.id not in answer.text and "balance" not in answer.text, path
            assert answer.status_code in (404, 405) or answer.text == "the app", path
    assert office.ledger.authenticate(bob.secret)


def test_dots_cannot_turn_one_call_into_another(office, staff):
    gateway = Gateway(staff.settings)
    for value in (".", ".."):
        with pytest.raises(UnknownId):
            gateway.send("GET", "/admin/users/{user_id}/keys", {"user_id": value})
    odd = gateway.send("GET", "/admin/users/{user_id}", {"user_id": f"x/../{office.ann.id}?a#b"})
    assert odd.status_code == 404
    gateway.close()
    assert staff.signed_in("zoe@example.com").get("/api/users/%2E%2E/keys").status_code == 404


def test_every_staff_change_names_the_person(staff, office):
    browser = staff.signed_in("zoe@example.com")
    path = f"/api/users/{office.ann.id}"
    credit = {"amount": "2", "reason": "x", "operation_id": f"form-{office.ann.id}"}
    # Whatever the browser claims, the session says who it is.
    claim = {"X-Staff-Email": "yan@example.com"}
    for _ in range(2):  # A form that is sent twice adds its credit once.
        answer = browser.post(path + "/credits", json=credit, headers=claim)
        assert Decimal(answer.json()["balance"]) == 7
    assert browser.patch(path, json={"name": "Ann B"}, headers=claim).json()["name"] == "Ann B"
    log = browser.get("/api/audit", params={"limit": 2}).json()["data"]
    assert [(c["action"], c["target"], c["staff"]) for c in log] == [
        ("user.change", office.ann.id, "zoe@example.com"),
        ("credit.add", office.ann.id, "zoe@example.com"),
    ]


def test_staff_search_reaches_the_gateway_as_it_was_typed(staff, office):
    browser = staff.signed_in("zoe@example.com")
    odd = office.ledger.create_user(f"R&D 100% + #1 é {office.ann.id}")
    found = browser.get("/api/users", params={"search": f"r&d 100% + #1 É {office.ann.id}"})
    assert [u["id"] for u in found.json()["data"]] == [odd]


def test_the_gateways_own_refusals_are_passed_on(staff):
    browser = staff.signed_in("zoe@example.com")
    missing = browser.get("/api/users/nobody")
    assert missing.status_code == 404 and missing.json()["error"]["message"] == "Unknown user"
    assert browser.post("/api/users", content=b"{").status_code == 400


def test_too_much_is_not_passed_on(staff):
    answer = staff.signed_in("zoe@example.com").post("/api/users", content=b"x" * 70_000)
    assert answer.status_code == 413


@pytest.mark.parametrize("origin", [None, "null", "https://evil.example", "http://127.0.0.1"])
def test_a_form_from_another_website_is_refused(staff, office, origin):
    browser = staff.signed_in("zoe@example.com")
    path = f"/api/users/{office.ann.id}/credits"
    body = {"amount": "2", "reason": "x", "operation_id": "evil"}
    del browser.headers["origin"]
    headers = {} if origin is None else {"Origin": origin}
    for method in ("POST", "PUT", "DELETE", "OPTIONS"):
        assert browser.request(method, path, json=body, headers=headers).status_code == 403
    assert Decimal(office.ledger.balance(office.ann.id)["balance"]) == 5


def test_prices_are_public_and_the_gateway_is_asked_rarely(customers, office, monkeypatch):
    asked, real = [], Gateway.send
    monkeypatch.setattr(
        Gateway, "send", lambda self, *a, **k: asked.append(a) or real(self, *a, **k)
    )
    browser = customers.browser()
    answers = [browser.get("/api/prices") for _ in range(5)]
    (price,) = answers[0].json()["data"]
    assert (price["model"], price["input_per_million"]) == ("fake-model", "1")
    assert "public" in answers[4].headers["cache-control"] and len(asked) == 1


def test_a_gateway_that_is_down_signs_nobody_out(portals, office, resend, caplog):
    up = portals("customer")
    cookies = up.signed_in(office.ann.email).cookies
    down = portals("customer", gateway_url="http://127.0.0.1:9", database=up.settings.database)
    browser = down.browser()
    browser.cookies = cookies
    for path in ("/api/balance", "/api/session", "/api/prices"):
        answer = browser.get(path)
        assert answer.status_code == 502 and answer.json()["error"]["type"] == "api_error"
    assert browser.get("/").text == "the app"
    assert browser.post("/api/sign-in/code", json={"email": office.bob.email}).status_code == 202
    assert up.browser().get("/api/balance", headers={}).status_code == 401
    back = up.browser()
    back.cookies = cookies
    assert back.get("/api/balance").status_code == 200
    assert office.keys["portal"] not in caplog.text and office.ann.email not in caplog.text


def test_a_wrong_gateway_key_is_not_the_persons_fault(portals, office, caplog):
    portal = portals("customer", gateway_key=office.ann.secret)
    assert portal.browser().get("/api/prices").status_code == 502
    message = json.loads(caplog.records[-1].message)
    assert message == {"event": "gateway_unreachable", "reason": "key refused with 403"}
    assert office.ann.secret not in caplog.text


def test_a_gateway_that_answers_strangely_is_unreachable(portals, office, monkeypatch):
    portal = portals("customer")
    browser = portal.signed_in(office.ann.email)
    monkeypatch.setattr(Gateway, "send", lambda *a, **k: httpx2.Response(500, text="a secret"))
    for path in ("/api/balance", "/api/prices"):
        answer = browser.get(path)
        assert answer.status_code == 502 and "secret" not in answer.text


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_browser_that_leaves_in_the_middle_is_no_error(staff, method):
    """Left alone, it would raise, and the server would log a trace each time somebody moves on."""
    browser = staff.signed_in("zoe@example.com")
    cookies = "; ".join(f"{name}={value}" for name, value in browser.cookies.items())
    headers = {"cookie": cookies, "origin": staff.settings.public_url, "content-length": "9"}
    scope = {
        "type": "http",
        "method": method,
        "path": "/api/users",
        "query_string": b"",
        "headers": [(name.encode(), value.encode()) for name, value in headers.items()],
    }
    sent = []

    async def receive():
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    asyncio.run(create_app(staff.settings)(scope, receive, send))
    assert sent[0]["status"] == 499
