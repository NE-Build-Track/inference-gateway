"""Report reads: indexed, paged in SQL, and run off the event loop."""

import asyncio
import base64
import hashlib
import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from decimal import Decimal

import httpx2
import pytest

from inference_gateway.adapters.admin_api import create_admin_app
from inference_gateway.adapters.ledger import SCHEMA, SCHEMA_VERSION, STEPS, SQLiteLedger
from inference_gateway.core.accounting import Price

DAY = 86400
START = float(int(time.time()) - 20 * DAY)


@pytest.fixture
def book(tmp_path):
    ledger = SQLiteLedger(str(tmp_path / "retail.db"))
    alice, bob = ledger.create_user("Alice", "unlimited"), ledger.create_user("Bob", "unlimited")
    keys = {
        "admin": ledger.create_key(alice, "admin", frozenset({"reports", "admin"})),
        "alice": ledger.create_key(alice, "alice", frozenset({"inference", "reports"})),
        "bob": ledger.create_key(bob, "bob", frozenset({"inference", "reports"})),
    }
    for model in ("fake-model", "other-model"):
        ledger.set_price(Price(model, model, "usd", Decimal("1"), Decimal("2")))
    return ledger, keys


def insert(ledger, keys, rows):
    """Write request rows with exact timestamps; `begin` would stamp the current time."""
    with sqlite3.connect(ledger.path) as db:
        db.executemany(
            "INSERT INTO requests(id,user_id,key_id,model,backend,protocol,created,updated,"
            "price_version,outcome,input_tokens,output_tokens,billing_status) "
            "VALUES (?,?,?,?,'fake','openai',?,?,?,?,?,?,?)",
            [
                (
                    rid,
                    *owner(ledger, keys, who),
                    model,
                    created,
                    created,
                    model,
                    outcome,
                    10 if outcome == "succeeded" else None,
                    2 if outcome == "succeeded" else None,
                    "charged" if outcome == "succeeded" else "not_billable",
                )
                for rid, who, model, outcome, created in rows
            ],
        )
        db.executemany(
            "INSERT INTO entries VALUES (?,?,'charge','0.000014000','usd','measured usage',?)",
            [
                ("charge_" + rid, rid, created + 1)
                for rid, _, _, outcome, created in rows
                if outcome == "succeeded"
            ],
        )


def owner(ledger, keys, who):
    principal = ledger.authenticate(keys[who][1])
    return principal.user_id, principal.key_id


def client(ledger, who, keys):
    app = create_admin_app(ledger)
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearer " + keys[who][1]},
    )


def offset_cursor(params, end, offset):
    """The cursor format gateways issued before request lists moved to (created, id) positions."""
    items = sorted((k, str(v)) for k, v in params.items())
    query = hashlib.sha256(json.dumps(items).encode()).hexdigest()
    raw = json.dumps({"query": query, "end": end, "offset": offset}).encode()
    return base64.urlsafe_b64encode(raw).decode()


async def pages(c, path, params):
    found, page = [], None
    while True:
        result = await c.get(path, params={**params, **({"page": page} if page else {})})
        assert result.status_code == 200, result.text
        body = result.json()
        found.extend(body["data"])
        if not body["has_more"]:
            return found
        page = body["next_page"]


def test_a_new_ledger_has_the_whole_schema_and_opens_again_with_its_data(tmp_path):
    path = str(tmp_path / "retail.db")
    uid = SQLiteLedger(path).create_user("Alice")
    assert [u["id"] for u in SQLiteLedger(path).users()] == [uid]
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"entry_lookup", "report_window"} <= names


def test_a_version_5_ledger_takes_the_later_steps_and_keeps_its_data(tmp_path):
    path = str(tmp_path / "retail.db")
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA)
        db.executescript("""
            INSERT INTO users(id,name) VALUES ('usr_alice','Alice');
            INSERT INTO api_keys(id,user_id,name,digest,scopes,created)
              VALUES ('key_1','usr_alice','laptop','digest','["inference"]',1);
            INSERT INTO prices(version,model,currency,input_rate,output_rate)
              VALUES ('v1','m','usd','1','2');
            INSERT INTO requests(id,user_id,key_id,model,backend,protocol,created,updated,
              price_version,outcome,billing_status,input_tokens,output_tokens)
              VALUES ('req_1','usr_alice','key_1','m','b','openai',1,2,
              'v1','succeeded','charged',3,4);
            INSERT INTO entries VALUES ('charge_req_1','req_1','charge','0.000011','usd','usage',2);
            PRAGMA user_version=5;""")
    ledger = SQLiteLedger(path)
    SQLiteLedger(path)  # Opening it again takes no step twice.
    # A user from before balances owes nothing and is never refused.
    assert ledger.balance("usr_alice") == {
        "billing": "unlimited",
        "currency": "usd",
        "balance": "0",
        "held": "0",
        "available": "0",
    }
    ledger.credit("usr_alice", Decimal("5"), "top-up", "op-1")
    assert Decimal(ledger.balance("usr_alice")["balance"]) == 5
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT amount FROM entries").fetchall() == [("0.000011",)]
        row = db.execute("SELECT outcome,input_tokens,prepaid,hold FROM requests").fetchone()
    assert row == ("succeeded", 3, 0, None)


@pytest.mark.parametrize("version", [0, 5])
def test_two_processes_can_open_a_ledger_that_needs_its_schema(tmp_path, monkeypatch, version):
    path = str(tmp_path / "retail.db")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        if version:
            db.executescript(f"{SCHEMA}\nPRAGMA user_version={version};")
    both, real, seen = threading.Barrier(2), SQLiteLedger._version, threading.local()

    def read(db):
        found = real(db)
        if not hasattr(seen, "once"):
            seen.once = True
            both.wait(5)  # Both have read the old version before either changes it.
        return found

    monkeypatch.setattr(SQLiteLedger, "_version", staticmethod(read))
    with ThreadPoolExecutor(2) as pool:
        opened = list(pool.map(SQLiteLedger, [path, path]))
    opened[0].create_user("Alice")
    assert [u["name"] for u in opened[1].users()] == ["Alice"]
    with closing(sqlite3.connect(path)) as db:
        assert real(db) == SCHEMA_VERSION


def test_opening_waits_for_a_process_that_holds_the_new_file(tmp_path):
    path = str(tmp_path / "retail.db")
    with closing(sqlite3.connect(path, check_same_thread=False)) as other:
        other.execute("BEGIN EXCLUSIVE")
        release = threading.Timer(0.3, other.rollback)
        release.start()
        assert SQLiteLedger(path).users() == []
        release.join()


def test_a_failed_upgrade_leaves_the_ledger_as_it_was(tmp_path, monkeypatch):
    path = str(tmp_path / "retail.db")
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(f"{SCHEMA}\nPRAGMA user_version=5;")
    with monkeypatch.context() as broken:
        broken.setitem(STEPS, SCHEMA_VERSION, STEPS[SCHEMA_VERSION] + "\nnonsense;")
        with pytest.raises(sqlite3.OperationalError):
            SQLiteLedger(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert "billing" not in {r[1] for r in db.execute("PRAGMA table_info(users)")}
    assert SQLiteLedger(path).users() == []


@pytest.mark.parametrize("version", [1, 4, SCHEMA_VERSION + 1])
def test_a_ledger_another_release_made_is_refused_and_left_as_it_is(tmp_path, version):
    path = str(tmp_path / "retail.db")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE users(id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO users VALUES ('user_alice')")
        db.execute(f"PRAGMA user_version={version}")
    with pytest.raises(ValueError, match=f"schema version {version}: another release made this"):
        SQLiteLedger(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == version
        assert db.execute("SELECT id FROM users").fetchall() == [("user_alice",)]
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    assert tables == ["users"]


@pytest.mark.parametrize(
    "column",
    [
        "model",
        "currency",
        "input_rate",
        "output_rate",
        "cached_rate",
        "unit",
        "per_minute",
        "hold",
        "per_million_characters",
    ],
)
def test_no_part_of_a_price_version_can_be_changed(book, column):
    ledger, _ = book
    with closing(sqlite3.connect(ledger.path)) as db, db:
        with pytest.raises(sqlite3.IntegrityError, match="Price versions are immutable"):
            db.execute(f"UPDATE prices SET {column}='9'")
        db.execute("UPDATE prices SET active=0")


def test_report_reads_search_indexes_instead_of_scanning(book, monkeypatch):
    ledger, keys = book
    insert(
        ledger,
        keys,
        [
            (f"req_{i:03}", ("alice", "bob")[i % 2], "fake-model", "succeeded", START + i)
            for i in range(50)
        ],
    )
    statements = []
    original = SQLiteLedger.connection

    @contextmanager
    def traced(self):
        with original(self) as db:
            db.set_trace_callback(statements.append)
            yield db

    monkeypatch.setattr(SQLiteLedger, "connection", traced)
    for who in ("admin", "alice"):
        principal = ledger.authenticate(keys[who][1])
        ledger.rows(principal, START, START + DAY)
        ledger.rows(principal, START, START + DAY, filters=[("model", ["fake-model"])], limit=10)
        ledger.rows(principal, START, START + DAY, after=(START + 5, "req_005"), limit=10)
    monkeypatch.undo()
    reads = [s for s in statements if "FROM requests r" in s or "FROM entries WHERE" in s]
    assert len(reads) == 12
    with sqlite3.connect(ledger.path) as db:
        for statement in reads:
            plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + statement)]
            assert not [step for step in plan if step.startswith("SCAN")], (statement, plan)


async def test_request_list_filters_and_pages_in_sql(book):
    ledger, keys = book
    rows = [
        (
            f"req_{i:03}",
            ("alice", "bob")[i % 2],
            ("fake-model", "other-model")[i % 3 == 0],
            ("succeeded", "failed")[i % 5 == 0],
            START + 10 * (i // 2),  # Pairs share a timestamp, so ties must order by ID.
        )
        for i in range(40)
    ]
    insert(ledger, keys, rows)
    every = sorted(rows, key=lambda r: (r[4], r[0]))
    params = {"start_time": START, "end_time": START + DAY, "limit": 4}
    async with client(ledger, "admin", keys) as admin:
        listed = await pages(admin, "/admin/requests", params)
        assert [r["id"] for r in listed] == [r[0] for r in every]
        chosen = {**params, "models": "fake-model", "outcomes": "succeeded"}
        listed = await pages(admin, "/admin/requests", chosen)
        assert [r["id"] for r in listed] == [
            r[0] for r in every if r[2] == "fake-model" and r[3] == "succeeded"
        ]
        assert all(r["retail_amount"] == "0.000014000" for r in listed)
        bob = ledger.authenticate(keys["bob"][1]).user_id
        listed = await pages(admin, "/admin/requests", {**params, "user_ids": bob})
        assert [r["id"] for r in listed] == [r[0] for r in every if r[1] == "bob"]
        old = await admin.get(
            "/admin/requests",
            params={**params, "page": offset_cursor(params, START + DAY, 4)},
        )
        assert old.status_code == 200
        assert [r["id"] for r in old.json()["data"]] == [r[0] for r in every[4:8]]
        first = (await admin.get("/admin/requests", params=params)).json()
        misused = await admin.get("/admin/usage", params={**params, "page": first["next_page"]})
        assert misused.status_code == 400
        # Newest first is the exact reverse, ties included, with nothing lost between pages.
        newest = {**params, "order": "desc"}
        listed = await pages(admin, "/admin/requests", newest)
        assert [r["id"] for r in listed] == [r[0] for r in reversed(every)]
        listed = await pages(admin, "/admin/requests", {**newest, "user_ids": bob})
        assert [r["id"] for r in listed] == [r[0] for r in reversed(every) if r[1] == "bob"]
        first = (await admin.get("/admin/requests", params=newest)).json()
        turned = await admin.get("/admin/requests", params={**params, "page": first["next_page"]})
        assert turned.status_code == 400
        assert (
            await admin.get("/admin/requests", params={**params, "order": "up"})
        ).status_code == 400
        assert (
            await admin.get("/admin/usage", params={**params, "order": "desc"})
        ).status_code == 400


@pytest.mark.parametrize("path", ["/admin/usage", "/admin/costs", "/admin/wholesale"])
async def test_bucket_pages_match_a_single_full_read(book, path):
    ledger, keys = book
    rows = []
    for day in range(10):
        edge = START + day * DAY
        # Rows on, just before and just after each bucket edge, where a page boundary falls.
        for n, created in enumerate((edge, edge - 0.001, edge + 0.5, edge + DAY / 2)):
            if created >= START:
                rows.append(
                    (f"req_{day}_{n}", ("alice", "bob")[n % 2], "fake-model", "succeeded", created)
                )
    insert(ledger, keys, rows)
    params = {"start_time": START, "end_time": START + 10 * DAY, "bucket_width": "1d"}
    async with client(ledger, "admin", keys) as c:
        whole = (await c.get(path, params={**params, "limit": 1000})).json()["data"]
        assert len(whole) == 10
        assert all(bucket["results"] for bucket in whole)  # Every day has requests.
        assert await pages(c, path, {**params, "limit": 3}) == whole


async def test_row_cap_applies_to_one_page_and_not_to_request_lists(book):
    ledger, keys = book
    crowded = [
        (f"req_a{i:05}", "alice", "fake-model", "succeeded", START + i / 1000) for i in range(10001)
    ]
    quiet = [
        (f"req_b{i}", "alice", "fake-model", "succeeded", START + 5 * DAY + i) for i in range(3)
    ]
    insert(ledger, keys, crowded + quiet)
    params = {"start_time": START, "end_time": START + 7 * DAY, "bucket_width": "1d"}
    async with client(ledger, "admin", keys) as c:
        assert (await c.get("/admin/usage", params={**params, "limit": 7})).status_code == 400
        later = {**params, "limit": 2}
        result = await c.get(
            "/admin/usage",
            params={**later, "page": offset_cursor(later, START + 7 * DAY, 4)},
        )
        assert result.status_code == 200
        day_five = result.json()["data"][1]
        assert day_five["results"][0]["num_model_requests"] == 3
        listed = await c.get(
            "/admin/requests",
            params={"start_time": START, "end_time": START + 7 * DAY, "limit": 1000},
        )
        assert listed.status_code == 200 and listed.json()["has_more"]


async def test_reports_run_off_the_event_loop_two_at_a_time(book, monkeypatch):
    ledger, keys = book
    insert(ledger, keys, [("req_1", "alice", "fake-model", "succeeded", START + 1)])
    original, active, peak = SQLiteLedger.rows, [0], [0]

    def slow(self, *args, **kwargs):
        active[0] += 1
        peak[0] = max(peak[0], active[0])
        try:
            time.sleep(0.3)  # A large read, holding its thread the way SQLite does.
            return original(self, *args, **kwargs)
        finally:
            active[0] -= 1

    monkeypatch.setattr(SQLiteLedger, "rows", slow)
    gaps, done = [], asyncio.Event()

    async def heartbeat():
        last = time.perf_counter()
        while not done.is_set():
            await asyncio.sleep(0.01)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    params = {"start_time": START, "end_time": START + DAY}
    async with client(ledger, "admin", keys) as c:
        beat = asyncio.create_task(heartbeat())
        started = time.perf_counter()
        results = await asyncio.gather(*(c.get("/admin/requests", params=params) for _ in range(4)))
        elapsed = time.perf_counter() - started
        done.set()
        await beat
    assert [r.status_code for r in results] == [200] * 4
    assert peak[0] == 2
    assert elapsed >= 0.6  # Four reads, two at a time.
    assert max(gaps) < 0.15  # The loop kept running throughout.
