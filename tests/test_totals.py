"""The totals behind the overview, checked against adding up the requests one by one."""

import random
import sqlite3
import time
from collections import defaultdict
from decimal import Decimal

import httpx2
import pytest

from inference_gateway.adapters.admin_api import create_admin_app
from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.core.accounting import Price

DAY = 86400
START = int(time.time()) - 10 * DAY
COUNTS = ("input_tokens", "output_tokens", "seconds", "characters", "images")


@pytest.fixture
def book(tmp_path):
    ledger = SQLiteLedger(str(tmp_path / "retail.db"))
    users = [ledger.create_user(name, "unlimited") for name in ("Ann", "Bob")]
    key_id, secret = ledger.create_key(users[0], "admin", frozenset({"admin"}))
    for model, currency in (("chat", "usd"), ("voice", "usd"), ("speech", "eur")):
        ledger.set_price(Price(model, model, currency, Decimal(1), Decimal(2)))
    return ledger, users, key_id, secret


def fill(ledger, users, key_id, count, seed=7):
    """Requests of every kind, some of them exactly on the edges of a day or of the window."""
    pick = random.Random(seed)
    requests, entries = [], []
    for i in range(count):
        rid, model = f"req_{i:06}", pick.choice(("chat", "chat", "voice", "speech"))
        created = pick.choice(
            (START, START + DAY, START + 3 * DAY, START + pick.random() * 3 * DAY)
        )
        billing = pick.choice(("charged", "charged", "pending", "not_billable"))
        status = pick.choice(("observed", "observed", "none", "pending"))
        cost = (f"0.{pick.randrange(10**12):012}", pick.choice(("usd", "usd", "eur")))
        requests.append(
            (
                *(
                    rid,
                    pick.choice(users),
                    key_id,
                    model,
                    "fake",
                    "openai",
                    created,
                    created,
                    model,
                ),
                pick.choice(("succeeded", "succeeded", "failed", "interrupted", "disconnected")),
                *(pick.choice((None, pick.randrange(9999))) for _ in COUNTS),
                *(billing, status),
                *(cost if status == "observed" else (None, None)),
            )
        )
        currency = "eur" if model == "speech" else "usd"
        amounts = [f"{pick.random():.9f}"] if billing == "charged" else []
        # A correction can come after any request, and older ones are in scientific notation.
        amounts += [pick.choice(("-0.1", "3E-7"))] if pick.random() < 0.2 else []
        entries += [
            (f"{rid}_{n}", rid, "adjustment" if n else "charge", amount, currency, "x", created)
            for n, amount in enumerate(amounts)
        ]
    with sqlite3.connect(ledger.path) as db:
        db.executemany(
            "INSERT INTO requests(id,user_id,key_id,model,backend,protocol,created,updated,"
            f"price_version,outcome,{','.join(COUNTS)},billing_status,wholesale_status,"
            f"wholesale_amount,wholesale_currency) VALUES ({','.join('?' * 19)})",
            requests,
        )
        db.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?)", entries)


def client(ledger, secret):
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=create_admin_app(ledger)),
        base_url="http://test",
        headers={"Authorization": "Bearer " + secret},
    )


def added_up(rows):
    """What the total of these requests must be, from the amounts that each one shows."""
    total = {name: sum(r[name] or 0 for r in rows) for name in COUNTS} | {"requests": len(rows)}
    total["failed"] = sum(r["outcome"] in ("failed", "interrupted") for r in rows)
    money = {name: defaultdict(Decimal) for name in ("charges", "costs", "margins")}
    unknown = {"charge_unknown": 0, "cost_unknown": 0, "margin_unknown": 0}
    for r in rows:
        charge, cost, paid_in = r["retail_amount"], r["wholesale_amount"], r["wholesale_currency"]
        if r["wholesale_status"] == "none":
            cost, paid_in = "0", r["currency"]
        if charge is not None:
            money["charges"][r["currency"]] += Decimal(charge)
        if cost is not None:
            money["costs"][paid_in] += Decimal(cost)
        if charge is not None and cost is not None and paid_in == r["currency"]:
            money["margins"][paid_in] += Decimal(charge) - Decimal(cost)
        else:
            unknown["margin_unknown"] += 1
        unknown["charge_unknown"] += charge is None
        unknown["cost_unknown"] += cost is None
    return total | unknown | money


def same(answer, rows):
    expected = added_up(rows)
    for name in ("charges", "costs", "margins"):
        given = {a["currency"]: Decimal(a["amount"]) for a in answer[name]}
        # A currency in which nothing was charged may be left out.
        assert {c: a for c, a in given.items() if a} == {
            c: a for c, a in expected[name].items() if a
        }
    for name, value in expected.items():
        assert name in ("charges", "costs", "margins") or answer[name] == value, name


@pytest.mark.parametrize("by", ["day", "model", "user"])
async def test_totals_are_what_the_requests_add_up_to(book, by):
    ledger, users, key_id, secret = book
    fill(ledger, users, key_id, 400)
    window = {"start_time": START, "end_time": START + 3 * DAY}
    part = {
        "day": lambda r: START + int(r["created"] - START) // DAY * DAY,
        "model": lambda r: r["model"],
        "user": lambda r: r["user_id"],
    }[by]
    field = {"day": "start_time", "model": "model", "user": "user_id"}[by]
    async with client(ledger, secret) as admin:
        rows = (await admin.get("/admin/requests", params={**window, "limit": 1000})).json()["data"]
        answer = (await admin.get("/admin/totals", params={**window, "by": by})).json()
        first = (await admin.get("/admin/totals", params={**window, "by": by, "limit": 1})).json()
    assert 250 < len(rows) < 400  # The end of the window is not in it.
    same(answer["total"], rows)
    groups = defaultdict(list)
    for row in rows:
        groups[part(row)].append(row)
    assert {r[field] for r in answer["data"]} == set(groups) and not answer["has_more"]
    for result in answer["data"]:
        same(result, groups[result[field]])
        others = {"start_time", "model", "user_id"} - {field}
        assert all(result[name] is None for name in others)
    order = [
        -r["start_time"] if by == "day" else -sum(Decimal(c["amount"]) for c in r["charges"])
        for r in answer["data"]
    ]
    assert order == sorted(order)
    assert first == {"total": answer["total"], "data": answer["data"][:1], "has_more": True}


async def test_a_customers_totals_hold_only_what_is_theirs(book):
    ledger, users, key_id, secret = book
    fill(ledger, users, key_id, 400)
    window = {"start_time": START, "end_time": START + 3 * DAY}
    async with client(ledger, secret) as admin:
        listed = {**window, "limit": 1000, "user_ids": users[1]}
        rows = (await admin.get("/admin/requests", params=listed)).json()["data"]
        path = f"/portal/users/{users[1]}/totals"
        answer = (await admin.get(path, params={**window, "by": "day"})).json()
    expected = added_up(rows)
    assert (
        50 < len(rows) == answer["total"]["requests"] == sum(r["requests"] for r in answer["data"])
    )
    charged = {a["currency"]: Decimal(a["amount"]) for a in answer["total"]["charges"]}
    assert charged == dict(expected["charges"])
    assert answer["total"]["charge_unknown"] == expected["charge_unknown"] > 0


async def test_more_requests_than_a_report_can_take(book):
    ledger, users, key_id, secret = book
    fill(ledger, users, key_id, 10_500)
    window = {"start_time": START, "end_time": START + 4 * DAY}
    async with client(ledger, secret) as admin:
        assert (await admin.get("/admin/costs", params=window)).status_code == 400
        answer = await admin.get("/admin/totals", params=window)
    assert answer.json()["total"]["requests"] == 10_500


async def test_an_empty_window_and_wrong_ones(book):
    ledger, _, _, secret = book
    async with client(ledger, secret) as admin:
        empty = (await admin.get("/admin/totals", params={"start_time": START})).json()
        assert empty["total"]["requests"] == 0 and empty["total"]["charges"] == empty["data"] == []
        for wrong in (
            {},
            {"start_time": "nan"},
            {"start_time": -1},
            {"start_time": START, "end_time": START},
            {"start_time": START, "end_time": START + 367 * DAY},
            {"start_time": START, "by": "key"},
            {"start_time": START, "limit": 0},
        ):
            assert (await admin.get("/admin/totals", params=wrong)).status_code == 400, wrong
