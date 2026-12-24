"""The private API's description: a client generated from it must be able to trust it.

`Office.client` holds every successful answer to its description, with no field missing or extra.
"""

import json
import time
from decimal import Decimal
from importlib.metadata import version

import pytest
from pydantic import ValidationError
from test_admin_api import Office

from inference_gateway.adapters.admin_api import create_admin_app
from inference_gateway.adapters.answers import OUTCOMES
from inference_gateway.adapters.reports import DESCRIBED
from inference_gateway.app import create_app
from inference_gateway.core.accounting import Observation, Price
from inference_gateway.core.models import Finished
from inference_gateway.testing import FakeSupply

SAMPLES = {
    "order": "desc",
    "limit": 2,
    "bucket_width": "1d",
    "models": ["fake-model", "other"],
    "outcomes": ["succeeded", "running"],
}


@pytest.fixture
def office(tmp_path):
    """An office with a paid, a running and a failed request, and a price of every kind."""
    office = Office(tmp_path)
    ledger = office.ledger
    ledger.credit(office.customer, Decimal(5), "top-up", "op-0")
    ledger.set_price(Price.by_minute("m1", "voice", "usd", Decimal("0.08")))
    ledger.set_price(Price.by_image("i1", "draw", "usd", Decimal("0.04")))
    ledger.set_price(Price.by_character("c1", "say", "usd", Decimal(15)))
    who = ledger.authenticate(office.theirs)
    for name in ("paid", "running", "failed"):
        ledger.begin(name, who, "fake-model", "fake", "openai")
    ledger.record_usage("paid", Finished("stop", 30, 40, 10))
    ledger.outcome("paid", "succeeded")
    seen = Observation(
        "observed",
        job_id="job_1",
        amount="0.000001",
        currency="usd",
        attempts=({"id": "attempt_1", "amount": "0.000001"},),
        quantities={"input_tokens": 30},
        usage_source="runner",
    )
    ledger.observation("paid", seen)
    ledger.outcome("failed", "failed")
    ledger.observation("failed", Observation("none"))
    return office


def described(app):
    for path, operations in app.openapi()["paths"].items():
        for method, operation in operations.items():
            yield method.upper(), path, operation


def test_every_operation_has_a_name_of_its_own_and_a_described_answer(office):
    app = create_admin_app(office.ledger)
    assert app.version == create_app().version == version("inference-gateway")
    names = [operation["operationId"] for *_, operation in described(app)]
    assert len(names) == len(set(names)) == len(app.routes)
    for _, path, operation in described(app):
        assert operation["responses"].keys() in ({"200", "4XX"}, {"201", "4XX"}), path
        for status, answer in operation["responses"].items():
            schema = answer["content"]["application/json"]["schema"]
            assert "$ref" in schema or path == "/admin/openapi.json", (path, status)
        given = {p["name"] for p in operation.get("parameters", []) if p["in"] == "path"}
        assert given == {part[1:-1] for part in path.split("/") if part.startswith("{")}, path


async def test_every_described_answer_is_what_is_sent(office):
    ledger, customer = office.ledger, office.customer
    ledger.update_user(customer, email="ann@example.com")
    (key,) = ledger.keys(customer)
    credit = {"amount": "1", "reason": "x", "operation_id": "op-1"}
    price = {"version": "v2", "input_per_million": "1", "output_per_million": "2"}
    bodies = {
        "create_user": {"name": "New"},
        "change_user": {"name": "Renamed"},
        "add_credit": credit,
        "create_key": {},
        "set_price": {"model": "new-model", **price},
        "adjust_request": credit,
        "find_customer": {"email": "ann@example.com"},
        "create_customer_key": {},
        "add_to_allowance": {"amount": "1", "operation_id": "op-1"},
    }
    app = create_admin_app(ledger, supply=FakeSupply())
    async with office.client(app=app) as c:
        for method, path, operation in described(app):
            name, query = operation["operationId"], {}
            key_id = key["id"]
            if name.startswith(("rotate_", "revoke_")):  # Each of these ends the key it is given.
                key_id, _ = ledger.create_key(customer, "k", frozenset({"inference"}))
            for start in ("start_time", "starting_at"):
                if start in {p["name"] for p in operation.get("parameters", [])}:
                    query[start] = int(time.time()) - 60
            real = path.format(user_id=customer, key_id=key_id, version="i1", request_id="paid")
            answer = await c.request(method, real, params=query, json=bodies.get(name))
            assert answer.is_success, (name, answer.text)
    assert office.answered == {operation["operationId"] for *_, operation in described(app)}


@pytest.mark.parametrize("path", [p for p in DESCRIBED if "{request_id}" not in p])
async def test_a_report_takes_every_parameter_it_describes(office, path):
    app = create_admin_app(office.ledger)
    (operation,) = [o for _, p, o in described(app) if p == path]
    query = {p["name"]: p["schema"] for p in operation["parameters"] if p["in"] == "query"}
    now = int(time.time())
    (key,) = office.ledger.keys(office.customer)
    samples = SAMPLES | {
        "start_time": now - 3 * 86400,
        "end_time": now + 60,
        "starting_at": now - 3 * 86400,
        "ending_at": now + 60,
        "api_key_ids": [key["id"], "other"],
        "user_ids": [office.customer, "other"],
        "workspace_ids": [office.customer, "other"],
    }
    if "group_by" in query:
        samples["group_by"] = query["group_by"]["items"]["enum"]
    real = path.format(user_id=office.customer)
    given = {name: samples[name] for name in query if name != "page"}
    found = []
    async with office.client(app=app) as c:
        while True:
            answer = await c.get(real, params=given)
            assert answer.status_code == 200, answer.text
            body = answer.json()
            found += [r for bucket in body["data"] for r in bucket.get("results", [bucket])]
            if not body["has_more"]:
                break
            given["page"] = body["next_page"]
        for width in query.get("bucket_width", {}).get("enum", []):
            hour = {k: v for k, v in given.items() if k != "page"} | {"bucket_width": width}
            hour[next(iter(query))] = now - 3600
            assert (await c.get(real, params=hour)).status_code == 200
    assert found and all(set(samples.get("group_by", ())) <= set(r) for r in found)


async def test_every_outcome_a_request_can_have_is_described(office):
    who = office.ledger.authenticate(office.theirs)
    office.ledger.begin("left", who, "fake-model", "fake", "openai")
    office.ledger.outcome("left", "disconnected")
    async with office.client() as c:
        window = {"start_time": int(time.time()) - 60}
        before = (await c.get("/admin/requests", params=window)).json()["data"]
        office.ledger.recover()  # As at a restart, which finds one request still running.
        after = (await c.get("/admin/requests", params=window)).json()["data"]
        for row in after:
            assert (await c.get(f"/admin/requests/{row['id']}")).json() == row
    assert {row["outcome"] for row in before + after} == set(OUTCOMES)


async def test_keys_list_their_permissions(office):
    office.key(office.customer, "portal")
    async with office.client() as c:
        listed = (await c.get(f"/admin/users/{office.customer}/keys")).json()["data"]
    assert sorted(k["scopes"] for k in listed) == [["inference", "reports"], ["portal"]]


async def test_an_undescribed_field_fails_these_tests(office, monkeypatch):
    real = office.ledger.rows
    monkeypatch.setattr(
        office.ledger, "rows", lambda *a, **k: [{**r, "surprise": 1} for r in real(*a, **k)]
    )
    async with office.client() as c:
        with pytest.raises(ValidationError, match="surprise"):
            await c.get("/admin/requests", params={"start_time": int(time.time()) - 60})


async def test_an_answer_that_cannot_be_built_is_logged_without_its_values(
    office, monkeypatch, caplog
):
    kept = {**office.ledger.user(office.customer), "billing": "a private note"}
    monkeypatch.setattr(office.ledger, "user", lambda _: kept)
    async with office.client() as c:
        answer = await c.get(f"/admin/users/{office.customer}")
    assert answer.status_code == 500 and "private note" not in answer.text + caplog.text
    (record,) = [r for r in caplog.records if r.name == "inference_gateway"]
    assert json.loads(record.message) == {
        "event": "answer_not_built",
        "answer": "User",
        "fields": ["billing"],
    }
