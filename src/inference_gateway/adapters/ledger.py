"""SQLite authority for identity and retail; dated wholesale projections only.

A ledger starts empty at schema 5 and takes each later step, as one made at schema 5 or later does.
One with any other schema number was made by another release: it is refused and not changed.

Short synchronous transactions contain no network work. Each operation has its own
connection so CLI and server may safely coexist. One server process owns recovery.
"""

import fcntl
import hashlib
import json
import math
import secrets
import sqlite3
import threading
import time
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from inference_gateway.core.accounting import (
    CUSTOMER_SCOPES,
    DEFAULT_HOLD,
    QUANTUM,
    REALTIME,
    SCOPES,
    SETTLED_STATUSES,
    BalanceTooLow,
    Billing,
    Conflict,
    Missing,
    NoPrice,
    Observation,
    Price,
    Principal,
    Unit,
    email_address,
    next_refresh,
    plain,
)
from inference_gateway.core.models import Characters, Finished, Images, Seconds, Usage

SCHEMA = """
CREATE TABLE users(id TEXT PRIMARY KEY, name TEXT NOT NULL, disabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE api_keys(id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 name TEXT NOT NULL, digest TEXT UNIQUE NOT NULL, scopes TEXT NOT NULL, created REAL NOT NULL,
 expires REAL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE prices(version TEXT PRIMARY KEY, model TEXT NOT NULL, currency TEXT NOT NULL,
 input_rate TEXT NOT NULL, output_rate TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
 cached_rate TEXT, unit TEXT NOT NULL DEFAULT 'token', per_minute TEXT);
CREATE TABLE requests(id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 key_id TEXT NOT NULL REFERENCES api_keys(id), model TEXT NOT NULL, backend TEXT NOT NULL,
 protocol TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
 price_version TEXT NOT NULL REFERENCES prices(version), outcome TEXT NOT NULL DEFAULT 'running',
 input_tokens INTEGER, output_tokens INTEGER, billing_status TEXT NOT NULL DEFAULT 'pending',
 job_id TEXT, wholesale_status TEXT NOT NULL DEFAULT 'pending', wholesale_amount TEXT,
 wholesale_currency TEXT, wholesale_basis TEXT, attempts TEXT NOT NULL DEFAULT '[]',
 reconciled REAL, next_reconcile REAL NOT NULL DEFAULT 0,
 reconcile_failures INTEGER NOT NULL DEFAULT 0,
 report_pending INTEGER NOT NULL DEFAULT 1, wholesale_usage TEXT NOT NULL DEFAULT '{}',
 wholesale_usage_source TEXT, cached_input_tokens INTEGER, seconds INTEGER);
CREATE TABLE entries(id TEXT PRIMARY KEY, request_id TEXT NOT NULL REFERENCES requests(id),
 kind TEXT NOT NULL CHECK(kind IN ('charge','adjustment')), amount TEXT NOT NULL,
 currency TEXT NOT NULL, reason TEXT NOT NULL, created REAL NOT NULL);
CREATE UNIQUE INDEX one_charge ON entries(request_id) WHERE kind='charge';
CREATE INDEX report_requests ON requests(user_id,created,id);
CREATE INDEX pending_requests ON requests(next_reconcile);
-- A report reads one window of requests, then each request's entries. Without these, both reads
-- scan whole tables: the charge index is partial, and an admin report cannot use user_id first.
CREATE INDEX entry_lookup ON entries(request_id,created,id);
CREATE INDEX report_window ON requests(created,id);
CREATE TRIGGER immutable_entries_update BEFORE UPDATE ON entries BEGIN
 SELECT RAISE(ABORT,'Ledger entries are immutable'); END;
CREATE TRIGGER immutable_entries_delete BEFORE DELETE ON entries BEGIN
 SELECT RAISE(ABORT,'Ledger entries are immutable'); END;
CREATE TRIGGER immutable_price BEFORE UPDATE
 OF model,currency,input_rate,output_rate,cached_rate,unit,per_minute ON prices BEGIN
 SELECT RAISE(ABORT,'Price versions are immutable'); END;
"""
# Users who were there before balances keep working as they did: `unlimited`. A balance is kept
# beside its records, and always equals the credits less the entries of prepaid requests.
BALANCES = f"""
ALTER TABLE users ADD COLUMN billing TEXT NOT NULL DEFAULT 'unlimited'
 CHECK(billing IN ('prepaid','unlimited'));
ALTER TABLE users ADD COLUMN currency TEXT NOT NULL DEFAULT 'usd';
ALTER TABLE users ADD COLUMN balance TEXT NOT NULL DEFAULT '0';
ALTER TABLE prices ADD COLUMN hold TEXT NOT NULL DEFAULT '{DEFAULT_HOLD}';
ALTER TABLE requests ADD COLUMN prepaid INTEGER NOT NULL DEFAULT 0;
ALTER TABLE requests ADD COLUMN hold TEXT;
CREATE INDEX held_requests ON requests(user_id) WHERE hold IS NOT NULL;
CREATE TABLE credits(id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 amount TEXT NOT NULL, currency TEXT NOT NULL, reason TEXT NOT NULL, created REAL NOT NULL);
CREATE INDEX user_credits ON credits(user_id,created,id);
CREATE TRIGGER immutable_credits_update BEFORE UPDATE ON credits BEGIN
 SELECT RAISE(ABORT,'Credits are immutable'); END;
CREATE TRIGGER immutable_credits_delete BEFORE DELETE ON credits BEGIN
 SELECT RAISE(ABORT,'Credits are immutable'); END;
CREATE TRIGGER immutable_hold_price BEFORE UPDATE OF hold ON prices BEGIN
 SELECT RAISE(ABORT,'Price versions are immutable'); END;
"""
AUDIT = """
CREATE TABLE audit(id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL,
 actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT, detail TEXT NOT NULL);
CREATE TRIGGER immutable_audit_update BEFORE UPDATE ON audit BEGIN
 SELECT RAISE(ABORT,'The change log is immutable'); END;
CREATE TRIGGER immutable_audit_delete BEFORE DELETE ON audit BEGIN
 SELECT RAISE(ABORT,'The change log is immutable'); END;
"""
SPEECH = """
ALTER TABLE prices ADD COLUMN per_million_characters TEXT;
ALTER TABLE requests ADD COLUMN characters INTEGER;
CREATE TRIGGER immutable_characters_price BEFORE UPDATE OF per_million_characters ON prices BEGIN
 SELECT RAISE(ABORT,'Price versions are immutable'); END;
"""
PICTURES = """
ALTER TABLE prices ADD COLUMN per_image TEXT;
ALTER TABLE requests ADD COLUMN images INTEGER;
CREATE TRIGGER immutable_image_price BEFORE UPDATE OF per_image ON prices BEGIN
 SELECT RAISE(ABORT,'Price versions are immutable'); END;
"""
PORTAL = """
ALTER TABLE users ADD COLUMN email TEXT;
CREATE UNIQUE INDEX user_email ON users(email) WHERE email IS NOT NULL;
ALTER TABLE audit ADD COLUMN staff TEXT;
"""
# SCHEMA is number 5. Each later number is one step, and an earlier database takes those it lacks.
FIRST_VERSION = 5
STEPS = {6: BALANCES, 7: AUDIT, 8: SPEECH, 9: PICTURES, 10: PORTAL}
SCHEMA_VERSION = max(STEPS)
BUSY_SECONDS = 5  # How long a write waits for another one.
REPORT_FILTERS = frozenset({"key_id", "user_id", "model", "outcome"})
REPORT_ROW_LIMIT = 10000


@dataclass
class _Change:
    """A change log record, written by the transaction that makes the change."""

    actor: str
    action: str
    target: str | None
    detail: dict[str, Any]
    staff: str | None = None
    done: bool = False


class ReusedPriceVersion(Conflict):
    """A price version is one price for good, so a new price needs a new version."""

    def __init__(self, model: str, version: str) -> None:
        super().__init__(f"price version {version!r} of {model!r} was already used")


def _price(row: sqlite3.Row) -> Price:
    def rate(name: str) -> Decimal | None:
        return None if row[name] is None else Decimal(row[name])

    return Price(
        row["version"],
        row["model"],
        row["currency"],
        Decimal(row["input_rate"]),
        Decimal(row["output_rate"]),
        rate("cached_rate"),
        rate("per_minute"),
        Decimal(row["price_hold"] if "price_hold" in row.keys() else row["hold"]),  # noqa: SIM118
        rate("per_million_characters"),
        rate("per_image"),
    )


def is_customer_key(row: Mapping[str, Any] | sqlite3.Row) -> bool:
    return CUSTOMER_SCOPES.issuperset(json.loads(row["scopes"]))


class SQLiteLedger:
    def __init__(self, path: str) -> None:
        if path == ":memory:":
            raise ValueError("Accounting requires a file database")
        self.path = path
        self._local = threading.local()  # The change this thread is making, if it is logged.
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).touch(mode=0o600, exist_ok=True)
        Path(path).chmod(0o600)
        with self.connection() as db:
            self._use_wal(db)
            if self._version(db) != SCHEMA_VERSION:
                self._upgrade(db)
        Path(path).chmod(0o600)

    @staticmethod
    def _use_wal(db: sqlite3.Connection) -> None:
        """SQLite refuses this at once, without its usual wait, while another process does it."""
        give_up = time.monotonic() + BUSY_SECONDS
        while True:
            try:
                db.execute("PRAGMA journal_mode=WAL")
                return
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY or time.monotonic() > give_up:
                    raise
                time.sleep(0.02)

    @staticmethod
    def _version(db: sqlite3.Connection) -> int:
        return int(db.execute("PRAGMA user_version").fetchone()[0])

    def _upgrade(self, db: sqlite3.Connection) -> None:
        """Every change and the new number are one transaction, so a crash leaves none of them."""
        # Otherwise `executescript` commits first, which would let go of the lock.
        db.autocommit = True
        db.execute("BEGIN IMMEDIATE")
        # Read under the lock: another process may have upgraded while this one waited for it.
        version = self._version(db)
        if version == 0:
            db.executescript(SCHEMA)
            version = FIRST_VERSION
        elif not FIRST_VERSION <= version <= SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported accounting schema version {version}: another release made this "
                "database. Point GATEWAY_ACCOUNTING_DB at a new file"
            )
        for number in range(version + 1, SCHEMA_VERSION + 1):
            db.executescript(STEPS[number])
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        db.execute("COMMIT")

    @contextmanager
    def server_lock(self) -> Iterator[None]:
        """Fail closed if another server would recover this instance's active requests."""
        with open(self.path + ".lock", "a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Another gateway owns this accounting database") from None
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=BUSY_SECONDS)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
                self._log_change(db)
        finally:
            db.close()

    @property
    def _change(self) -> _Change | None:
        return getattr(self._local, "change", None)

    @contextmanager
    def recorded(
        self,
        actor: str,
        action: str,
        target: str | None = None,
        detail: dict[str, Any] | None = None,
        staff: str | None = None,
    ) -> Iterator[None]:
        """Logs the first ledger write made inside, in that write's own transaction.

        Both happen or neither does. A write that creates its target names it, and one that repeats
        an operation already applied logs nothing.
        """
        self._local.change = _Change(actor, action, target, detail or {}, staff)
        try:
            yield
        finally:
            self._local.change = None

    def _log_change(self, db: sqlite3.Connection) -> None:
        change = self._change
        if change is None or change.done:
            return
        change.done = True
        db.execute(
            "INSERT INTO audit(created,actor,action,target,detail,staff) VALUES (?,?,?,?,?,?)",
            (
                time.time(),
                change.actor,
                change.action,
                change.target,
                json.dumps(change.detail),
                change.staff,
            ),
        )

    def _created(self, target: str) -> None:
        if self._change is not None and self._change.target is None:
            self._change.target = target

    def _unchanged(self) -> None:
        if self._change is not None:
            self._change.done = True

    def note(self, action: str, operation_id: str) -> None:
        """Inside `recorded`: logs a change that was made outside this database, once per ID."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM audit WHERE action=? AND json_extract(detail,'$.operation_id')=?",
                (action, operation_id),
            ).fetchone():
                self._unchanged()

    def changes(self, limit: int = 100, before: int | None = None) -> list[dict[str, Any]]:
        with self.connection() as db:
            return [
                {**dict(r), "detail": json.loads(r["detail"])}
                for r in db.execute(
                    "SELECT * FROM audit WHERE ? IS NULL OR id<? ORDER BY id DESC LIMIT ?",
                    (before, before, limit),
                )
            ]

    def create_user(
        self,
        name: str,
        billing: Billing = "prepaid",
        currency: str = "usd",
        email: str | None = None,
    ) -> str:
        if not name.strip():
            raise ValueError("User name required")
        if len(currency) != 3 or not (currency.isascii() and currency.isalpha()):
            raise ValueError("Currency is three letters")
        address = None if email is None else email_address(email)
        uid = "usr_" + uuid4().hex
        with self._one_user_an_address(), self.connection() as db:
            db.execute(
                "INSERT INTO users(id,name,billing,currency,email) VALUES (?,?,?,?,?)",
                (uid, name, billing, currency.lower(), address),
            )
            self._created(uid)
        return uid

    @staticmethod
    @contextmanager
    def _one_user_an_address() -> Iterator[None]:
        try:
            yield
        except sqlite3.IntegrityError as exc:
            if "users.email" not in str(exc):
                raise
            raise Conflict("Another user has this email address") from None

    def users(
        self,
        search: str | None = None,
        balance_below: Decimal | None = None,
        after: str | None = None,
        limit: int | None = None,
        ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Users by name, with what their running requests hold and what is available.

        `search` is part of a name or address, or a whole ID. `balance_below` finds the enabled
        prepaid users with less than that. `after` is the last user of the page before. `ids` finds
        only those users, and leaves out an ID that nobody has.
        """
        where, params = ["1"], list[Any]()
        if search:
            where.append("(instr(folded(name),?) OR instr(folded(email),?) OR id=?)")
            params += [search.casefold(), search.casefold(), search]
        if balance_below is not None:
            where.append("billing='prepaid' AND NOT disabled AND below(balance,?)")
            params.append(str(balance_below))
        if ids is not None:
            where.append("id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(ids))
        with self.connection() as db:
            db.create_function("folded", 1, lambda text: (text or "").casefold())
            db.create_function("below", 2, lambda a, b: Decimal(a) < Decimal(b))
            db.execute("BEGIN")  # One view of the balances and of what is held from them.
            if after is not None:
                last = db.execute("SELECT name FROM users WHERE id=?", (after,)).fetchone()
                if not last:
                    raise Missing("Unknown user to continue after")
                where.append("(folded(name),id)>(?,?)")
                params += [last["name"].casefold(), after]
            found = db.execute(
                f"SELECT * FROM users WHERE {' AND '.join(where)} ORDER BY folded(name),id LIMIT ?",
                [*params, -1 if limit is None else limit],
            ).fetchall()
            return [self._with_holds(db, row) for row in found]

    def _with_holds(self, db: sqlite3.Connection, user: sqlite3.Row) -> dict[str, Any]:
        balance, held = Decimal(user["balance"]), self._held(db, user["id"])
        return {**dict(user), "held": plain(held), "available": plain(balance - held)}

    def customer(self, user_id: str | None = None, email: str | None = None) -> dict[str, Any]:
        """A user by ID or address, as the customer portal may know them: not if disabled."""
        with self.connection() as db:
            row = db.execute(
                "SELECT * FROM users WHERE (id=? OR email=?) AND NOT disabled",
                (user_id, None if email is None else email_address(email)),
            ).fetchone()
        if not row:
            raise Missing("Unknown user")
        return dict(row)

    def disable_user(self, user_id: str) -> None:
        with self.connection() as db:
            if not db.execute("UPDATE users SET disabled=1 WHERE id=?", (user_id,)).rowcount:
                raise Missing("Unknown user")

    def user(self, user_id: str) -> dict[str, Any]:
        with self.connection() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not row:
                raise Missing("Unknown user")
            return self._with_holds(db, row)

    def update_user(
        self,
        user_id: str,
        name: str | None = None,
        disabled: bool | None = None,
        billing: Billing | None = None,
        email: str | None = None,
    ) -> None:
        """Applies what is given. Disabling and billing take effect on the next request.

        An empty `email` removes the address.
        """
        if name is not None and not name.strip():
            raise ValueError("User name required")
        address = email_address(email) if email else email
        with self._one_user_an_address(), self.connection() as db:
            if not db.execute(
                "UPDATE users SET name=COALESCE(?,name),disabled=COALESCE(?,disabled),"
                "billing=COALESCE(?,billing),email=NULLIF(COALESCE(?,email),'') WHERE id=?",
                (name, disabled, billing, address, user_id),
            ).rowcount:
                raise Missing("Unknown user")

    def set_billing(self, user_id: str, billing: Billing) -> None:
        """Applies to the next request. One already admitted is settled as it was admitted."""
        with self.connection() as db:
            if not db.execute("UPDATE users SET billing=? WHERE id=?", (billing, user_id)).rowcount:
                raise Missing("Unknown user")

    def credit(self, user_id: str, amount: Decimal, reason: str, operation_id: str) -> None:
        """Adds money once per operation ID. A negative amount corrects an earlier one."""
        if (
            not reason.strip()
            or not operation_id
            or not amount.is_finite()
            or abs(amount) > Decimal("1000000000")
        ):
            raise ValueError("A credit needs a bounded amount, a reason and an operation ID")
        amount = amount.quantize(QUANTUM)
        if not amount:
            raise ValueError("A credit can't be zero")
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT currency FROM users WHERE id=?", (user_id,)).fetchone()
            if not user:
                raise Missing("Unknown user")
            previous = db.execute("SELECT * FROM credits WHERE id=?", (operation_id,)).fetchone()
            if previous:
                if (previous["user_id"], Decimal(previous["amount"]), previous["reason"]) != (
                    user_id,
                    amount,
                    reason,
                ):
                    raise Conflict("Conflicting credit operation ID")
                self._unchanged()
                return
            db.execute(
                "INSERT INTO credits VALUES (?,?,?,?,?,?)",
                (operation_id, user_id, plain(amount), user["currency"], reason, time.time()),
            )
            self._move(db, user_id, amount)

    def credits(self, user_id: str) -> list[dict[str, Any]]:
        with self.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM credits WHERE user_id=? ORDER BY created,id", (user_id,)
                )
            ]

    def balance(self, user_id: str) -> dict[str, str]:
        with self.connection() as db:
            db.execute("BEGIN")  # One view of the balance and of what is held from it.
            user = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not user:
                raise Missing("Unknown user")
            balance, held = Decimal(user["balance"]), self._held(db, user_id)
        return {
            "billing": user["billing"],
            "currency": user["currency"],
            "balance": plain(balance),
            "held": plain(held),
            "available": plain(balance - held),
        }

    @staticmethod
    def _move(db: sqlite3.Connection, user_id: str, amount: Decimal) -> None:
        row = db.execute("SELECT balance FROM users WHERE id=?", (user_id,)).fetchone()
        total = plain(Decimal(row["balance"]) + amount)
        db.execute("UPDATE users SET balance=? WHERE id=?", (total, user_id))

    @staticmethod
    def _held(db: sqlite3.Connection, user_id: str, but: str | None = None) -> Decimal:
        rows = db.execute(
            "SELECT id,hold FROM requests WHERE user_id=? AND hold IS NOT NULL", (user_id,)
        )
        return sum((Decimal(r["hold"]) for r in rows if r["id"] != but), Decimal(0))

    def extend_hold(self, request_id: str, seconds: int) -> bool:
        """Holds a session's time so far and one more minute. False: the balance can't cover it."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT r.user_id,r.prepaid,r.hold AS held,u.balance,p.*,p.hold AS price_hold "
                "FROM requests r JOIN prices p ON p.version=r.price_version "
                "JOIN users u ON u.id=r.user_id WHERE r.id=?",
                (request_id,),
            ).fetchone()
            if not row:
                raise Missing("Unknown request")
            if not row["prepaid"] or row["held"] is None:
                return True
            wanted = _price(row).set_aside(seconds)
            if Decimal(row["balance"]) - self._held(db, row["user_id"], request_id) < wanted:
                return False
            db.execute("UPDATE requests SET hold=? WHERE id=?", (plain(wanted), request_id))
            return True

    @staticmethod
    def _issue(
        db: sqlite3.Connection,
        user_id: str,
        name: str,
        scopes: frozenset[str],
        expires: float | None,
    ) -> tuple[str, str]:
        if not scopes or not scopes <= SCOPES:
            raise ValueError("Invalid key scopes")
        if expires is not None and (not math.isfinite(expires) or expires <= time.time()):
            raise ValueError("Expiry must be in the future")
        user = db.execute("SELECT disabled FROM users WHERE id=?", (user_id,)).fetchone()
        if not user or user["disabled"]:
            raise ValueError("User missing or disabled")
        kid = "key_" + uuid4().hex
        secret = "gw_" + secrets.token_urlsafe(32)
        db.execute(
            "INSERT INTO api_keys VALUES (?,?,?,?,?,?,?,0)",
            (
                kid,
                user_id,
                name,
                hashlib.sha256(secret.encode()).hexdigest(),
                json.dumps(sorted(scopes)),
                time.time(),
                expires,
            ),
        )
        return kid, secret

    def create_key(
        self,
        user_id: str,
        name: str,
        scopes: frozenset[str],
        expires: float | None = None,
        at_most: int | None = None,
    ) -> tuple[str, str]:
        """`at_most` refuses another key to a user who already has that many working ones."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            working = db.execute(
                "SELECT count(*) FROM api_keys WHERE user_id=? AND NOT revoked "
                "AND (expires IS NULL OR expires>?)",
                (user_id, time.time()),
            ).fetchone()[0]
            if at_most is not None and working >= at_most:
                raise Conflict(f"A user can have {at_most} keys. Revoke one first")
            issued = self._issue(db, user_id, name, scopes, expires)
            self._created(issued[0])
            return issued

    def keys(self, user_id: str | None = None) -> list[dict[str, Any]]:
        with self.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT id,user_id,name,scopes,created,expires,revoked FROM api_keys "
                    "WHERE (? IS NULL OR user_id=?) ORDER BY id",
                    (user_id, user_id),
                )
            ]

    @staticmethod
    def _check_owner(db: sqlite3.Connection, key_id: str, customer: str | None) -> None:
        """A customer changes only their own keys, and none that may do more than a customer."""
        if customer is None:
            return
        row = db.execute(
            "SELECT scopes FROM api_keys WHERE id=? AND user_id=?", (key_id, customer)
        ).fetchone()
        if not row or not is_customer_key(row):
            raise Missing("Unknown key")

    def revoke_key(self, key_id: str, customer: str | None = None) -> None:
        with self.connection() as db:
            self._check_owner(db, key_id, customer)
            if not db.execute("UPDATE api_keys SET revoked=1 WHERE id=?", (key_id,)).rowcount:
                raise Missing("Unknown key")

    def rotate_key(self, key_id: str, customer: str | None = None) -> tuple[str, str]:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._check_owner(db, key_id, customer)
            row = db.execute(
                "SELECT * FROM api_keys WHERE id=? AND revoked=0", (key_id,)
            ).fetchone()
            if not row:
                raise Missing("Unknown or revoked key")
            result = self._issue(
                db,
                row["user_id"],
                row["name"],
                frozenset(json.loads(row["scopes"])),
                row["expires"],
            )
            db.execute("UPDATE api_keys SET revoked=1 WHERE id=?", (key_id,))
            return result

    def authenticate(self, secret: str) -> Principal | None:
        digest = hashlib.sha256(secret.encode()).hexdigest()
        with self.connection() as db:
            row = db.execute(
                "SELECT k.* FROM api_keys k JOIN users u ON u.id=k.user_id "
                "WHERE digest=? AND revoked=0 AND disabled=0 AND (expires IS NULL OR expires>?)",
                (digest, time.time()),
            ).fetchone()
        return (
            Principal(row["user_id"], row["id"], frozenset(json.loads(row["scopes"])))
            if row
            else None
        )

    def set_price(self, price: Price) -> None:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM prices WHERE version=?", (price.version,)).fetchone():
                raise ReusedPriceVersion(price.model, price.version)
            self._activate(db, price)

    def seed_prices(self, prices: Iterable[Price]) -> tuple[str, ...]:
        """Gives a first price to each model that never had one. All of them, or none.

        A model that has had a price keeps what the database says, even that it isn't for sale. The
        models whose price here differs from the active one are returned.
        """
        differ = []
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            for price in prices:
                held = [
                    (_price(row), row["active"])
                    for row in db.execute("SELECT * FROM prices WHERE model=?", (price.model,))
                ]
                if not held:
                    if db.execute(
                        "SELECT 1 FROM prices WHERE version=?", (price.version,)
                    ).fetchone():
                        raise ReusedPriceVersion(price.model, price.version)
                    self._activate(db, price)
                elif (replace(price, currency=price.currency.lower()), 1) not in held:
                    differ.append(price.model)
        return tuple(differ)

    def retire_price(self, version: str) -> None:
        """Stops new requests at this price. Its model isn't for sale until another is set."""
        with self.connection() as db:
            if not db.execute("UPDATE prices SET active=0 WHERE version=?", (version,)).rowcount:
                raise Missing("Unknown price version")

    def _activate(self, db: sqlite3.Connection, price: Price) -> None:
        db.execute("UPDATE prices SET active=0 WHERE model=?", (price.model,))

        def text(rate: Decimal | None) -> str | None:
            return None if rate is None else str(rate)

        db.execute(
            "INSERT INTO prices(version,model,currency,input_rate,output_rate,active,cached_rate,"
            "unit,per_minute,hold,per_million_characters,per_image) "
            "VALUES (?,?,?,?,?,1,?,?,?,?,?,?)",
            (
                price.version,
                price.model,
                price.currency.lower(),
                text(price.input_per_million),
                text(price.output_per_million),
                text(price.cached_input_per_million),
                price.unit,
                text(price.per_minute),
                str(price.hold),
                text(price.per_million_characters),
                text(price.per_image),
            ),
        )

    def prices(self) -> list[dict[str, Any]]:
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT * FROM prices ORDER BY model,version")]

    def begin(
        self,
        request_id: str,
        principal: Principal,
        model: str,
        backend: str,
        protocol: str,
        unit: Unit = "token",
        count: int = 0,
        recording: bool = False,
    ) -> bool:
        """Admits a request, or raises. True: it holds part of a prepaid balance."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            price = db.execute(
                "SELECT * FROM prices WHERE model=? AND active=1 AND unit=?",
                (model, unit),
            ).fetchone()
            if not price:
                raise NoPrice("No retail price configured for model")
            user = db.execute(
                "SELECT billing,currency,balance FROM users WHERE id=?", (principal.user_id,)
            ).fetchone()
            prepaid, hold = user["billing"] == "prepaid", Decimal(0)
            if prepaid and not _price(price).free:
                # One transaction checks and holds, so simultaneous requests can't share money.
                if price["currency"] != user["currency"]:
                    raise BalanceTooLow(
                        f"This model is priced in {price['currency']}, "
                        f"and your balance is in {user['currency']}."
                    )
                hold = _price(price).set_aside(count=count, recording=recording)
                available = Decimal(user["balance"]) - self._held(db, principal.user_id)
                # A price may hold nothing, but it still needs a balance to charge.
                if available <= 0 or available < hold:
                    raise BalanceTooLow
            now = time.time()
            db.execute(
                "INSERT INTO "
                "requests(id,user_id,key_id,model,backend,protocol,created,updated,price_version,"
                "prepaid,hold) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    request_id,
                    principal.user_id,
                    principal.key_id,
                    model,
                    backend,
                    protocol,
                    now,
                    now,
                    price["version"],
                    prepaid,
                    plain(hold) if hold else None,
                ),
            )
            return bool(hold)

    def record_measured(self, request_id: str, usage: Usage) -> None:
        """Charges a request by whatever it was measured in."""
        if isinstance(usage, Characters | Images):
            self.record_count(request_id, usage)
        elif isinstance(usage, Seconds):
            self.record_session(request_id, usage.count, None, "audio time")
        else:
            self.record_usage(request_id, usage)

    def record_usage(self, request_id: str, usage: Finished) -> None:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT r.*,p.version,p.currency,p.input_rate,p.output_rate,p.cached_rate,"
                "p.per_minute,p.per_million_characters,p.per_image,p.hold AS price_hold "
                "FROM requests r "
                "JOIN prices p ON p.version=r.price_version "
                "WHERE r.id=?",
                (request_id,),
            ).fetchone()
            if not row:
                raise Missing("Unknown request")
            if row["input_tokens"] is not None:
                if (row["input_tokens"], row["output_tokens"], row["cached_input_tokens"] or 0) != (
                    usage.input_tokens,
                    usage.output_tokens,
                    usage.cached_input_tokens,
                ):
                    raise ValueError("Conflicting usage; use an explicit adjustment")
                return
            price = _price(row)
            self._charge(db, request_id, row, price, price.charge(usage), "measured usage")
            db.execute(
                "UPDATE requests SET "
                "input_tokens=?,output_tokens=?,cached_input_tokens=?,"
                "billing_status='charged',hold=NULL,updated=? WHERE id=?",
                (
                    usage.input_tokens,
                    usage.output_tokens,
                    usage.cached_input_tokens,
                    time.time(),
                    request_id,
                ),
            )

    def record_session(
        self, request_id: str, seconds: int, usage: Finished | None, reason: str = "session time"
    ) -> None:
        """Charges a session's or recording's time once. Tokens a runner reported are only kept."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT r.seconds,r.user_id,r.prepaid,p.* FROM requests r "
                "JOIN prices p ON p.version=r.price_version "
                "WHERE r.id=?",
                (request_id,),
            ).fetchone()
            if not row:
                raise Missing("Unknown request")
            if row["seconds"] is not None:
                if row["seconds"] != seconds:
                    raise ValueError("Conflicting duration; use an explicit adjustment")
                return
            price = _price(row)
            self._charge(db, request_id, row, price, price.charge_time(seconds), reason)
            db.execute(
                "UPDATE requests SET seconds=?,input_tokens=?,output_tokens=?,"
                "cached_input_tokens=?,billing_status='charged',hold=NULL,updated=? WHERE id=?",
                (
                    seconds,
                    *(
                        (None, None, None)
                        if usage is None
                        else (usage.input_tokens, usage.output_tokens, usage.cached_input_tokens)
                    ),
                    time.time(),
                    request_id,
                ),
            )

    def record_count(self, request_id: str, used: Characters | Images) -> None:
        """Charges speech once for the characters of its text, or images once for their number."""
        spoken = isinstance(used, Characters)
        column = "characters" if spoken else "images"
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                f"SELECT r.{column},r.user_id,r.prepaid,p.* FROM requests r "
                "JOIN prices p ON p.version=r.price_version WHERE r.id=?",
                (request_id,),
            ).fetchone()
            if not row:
                raise Missing("Unknown request")
            if row[column] is not None:
                if row[column] != used.count:
                    raise ValueError(f"Conflicting {column}; use an explicit adjustment")
                return
            price = _price(row)
            if spoken:
                charge, reason = price.charge_characters(used.count), "characters spoken"
            else:
                charge, reason = price.charge_images(used.count), "images made"
            self._charge(db, request_id, row, price, charge, reason)
            db.execute(
                f"UPDATE requests SET {column}=?,billing_status='charged',hold=NULL,updated=? "
                "WHERE id=?",
                (used.count, time.time(), request_id),
            )

    def _charge(
        self,
        db: sqlite3.Connection,
        request_id: str,
        row: sqlite3.Row,
        price: Price,
        amount: Decimal,
        reason: str,
    ) -> None:
        """A request's one charge, taken from the balance if the request is prepaid."""
        db.execute(
            "INSERT INTO entries VALUES (?,?,?,?,?,?,?)",
            (
                "charge_" + request_id,
                request_id,
                "charge",
                plain(amount),
                price.currency,
                reason,
                time.time(),
            ),
        )
        if row["prepaid"]:
            self._move(db, row["user_id"], -amount)

    def adjustment(self, request_id: str, amount: Decimal, reason: str, operation_id: str) -> None:
        if (
            not reason.strip()
            or not operation_id
            or not amount.is_finite()
            or abs(amount) > Decimal("1000000000")
        ):
            raise ValueError("Adjustment requires bounded amount, reason and operation ID")
        amount = amount.quantize(QUANTUM)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT r.user_id,r.prepaid,p.currency,u.currency AS paid_in FROM requests r "
                "JOIN prices p ON p.version=r.price_version JOIN users u ON u.id=r.user_id "
                "WHERE r.id=?",
                (request_id,),
            ).fetchone()
            if not row:
                raise Missing("Unknown request")
            previous = db.execute(
                "SELECT * FROM entries WHERE id=?", ("adjust_" + operation_id,)
            ).fetchone()
            if previous:
                if (previous["request_id"], Decimal(previous["amount"]), previous["reason"]) != (
                    request_id,
                    amount,
                    reason,
                ):
                    raise Conflict("Conflicting adjustment operation ID")
                self._unchanged()
                return
            if row["prepaid"] and amount and row["currency"] != row["paid_in"]:
                # Only a free model's request can differ: any other needs a balance in its currency.
                raise ValueError(
                    f"This request is priced in {row['currency']}, and the user's balance is in "
                    f"{row['paid_in']}. Credit the balance instead"
                )
            db.execute(
                "INSERT INTO entries VALUES (?,?,?,?,?,?,?)",
                (
                    "adjust_" + operation_id,
                    request_id,
                    "adjustment",
                    plain(amount),
                    row["currency"],
                    reason,
                    time.time(),
                ),
            )
            if row["prepaid"]:
                self._move(db, row["user_id"], -amount)

    def outcome(self, request_id: str, status: str) -> None:
        with self.connection() as db:
            db.execute(
                "UPDATE requests SET outcome=?,hold=NULL,updated=? "
                "WHERE id=? AND outcome='running'",
                (status, time.time(), request_id),
            )

    def recover(self) -> None:
        with self.connection() as db:
            db.execute(
                "UPDATE requests SET outcome='interrupted',hold=NULL,updated=? "
                "WHERE outcome='running'",
                (time.time(),),
            )

    def due(self, backend: str, limit: int = 100) -> list[dict[str, Any]]:
        with self.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM requests WHERE backend=? AND next_reconcile<=? "
                    "AND outcome!='running' ORDER BY next_reconcile,created LIMIT ?",
                    (backend, time.time(), limit),
                )
            ]

    def observation(self, request_id: str, value: Observation) -> None:
        if value.usage is not None:
            self.record_usage(request_id, value.usage)
        with self.connection() as db:
            now = time.time()
            row = db.execute(
                "SELECT created,input_tokens,characters,images,seconds,protocol "
                "FROM requests WHERE id=?",
                (request_id,),
            ).fetchone()
            if not row:
                raise Missing("Unknown request")
            # Nothing left to learn once the cost is final and the engine has the usage, or there
            # is no usage to give it.
            settled = value.status in SETTLED_STATUSES and (
                value.usage_reported
                or (
                    row["input_tokens"] is None
                    and row["characters"] is None
                    and row["images"] is None
                    and (row["seconds"] is None or row["protocol"] == REALTIME)
                )
            )
            db.execute(
                "UPDATE requests SET "
                "job_id=COALESCE(?,job_id),wholesale_status=?,wholesale_amount=?, "
                "wholesale_currency=?,wholesale_basis=?,attempts=?,reconciled=?,next_reconcile=?, "
                "reconcile_failures=0,report_pending=?,wholesale_usage=?,"
                "wholesale_usage_source=? WHERE id=?",
                (
                    value.job_id,
                    value.status,
                    value.amount,
                    value.currency,
                    value.basis,
                    json.dumps(value.attempts),
                    now,
                    next_refresh(now, row["created"], settled),
                    not value.usage_reported,
                    json.dumps(value.quantities),
                    value.usage_source,
                    request_id,
                ),
            )
            if value.status == "none":
                db.execute(
                    "UPDATE requests SET billing_status='not_billable' WHERE id=? AND "
                    "input_tokens IS NULL AND seconds IS NULL AND characters IS NULL "
                    "AND images IS NULL",
                    (request_id,),
                )

    def bind_job(self, request_id: str, job_id: str) -> None:
        with self.connection() as db:
            db.execute(
                "UPDATE requests SET job_id=? WHERE id=? AND (job_id IS NULL OR job_id=?)",
                (job_id, request_id, job_id),
            )

    def retry_reconciliation(self, request_id: str) -> None:
        with self.connection() as db:
            if not db.execute(
                "UPDATE requests SET next_reconcile=0,reconcile_failures=0 WHERE id=?",
                (request_id,),
            ).rowcount:
                raise Missing("Unknown request")

    def reconcile_failed(self, request_id: str) -> None:
        with self.connection() as db:
            row = db.execute(
                "SELECT reconcile_failures FROM requests WHERE id=?", (request_id,)
            ).fetchone()
            failures = row[0] + 1
            delay = min(3600, 5 * 2 ** min(failures, 10))
            # After eight failures retain evidence for explicit operator redrive.
            next_at = time.time() + delay if failures < 8 else 253402300799
            db.execute(
                "UPDATE requests SET reconcile_failures=?,next_reconcile=? WHERE id=?",
                (failures, next_at, request_id),
            )

    def get_request(self, principal: Principal, request_id: str) -> dict[str, Any] | None:
        with self.connection() as db:
            row = db.execute("SELECT created FROM requests WHERE id=?", (request_id,)).fetchone()
        if not row:
            return None
        records = self.rows(principal, row["created"], row["created"] + 1, request_id)
        return records[0] if records else None

    def rows(
        self,
        principal: Principal,
        start: float,
        end: float,
        request_id: str | None = None,
        *,
        filters: Sequence[tuple[str, Sequence[str]]] = (),
        after: tuple[float, str] | None = None,
        offset: int = 0,
        limit: int | None = None,
        newest_first: bool = False,
    ) -> list[dict[str, Any]]:
        """Requests in [start, end) ordered by (created, id), each with its entries.

        Each filter is a column and its allowed values; filters combine with AND. `after` resumes
        after a (created, id) position. Without a limit, more than 10,000 rows is an error.
        """
        where = ["r.created>=?", "r.created<?"]
        params: list[Any] = [start, end]
        if not principal.permits("admin"):
            where.append("r.user_id=?")
            params.append(principal.user_id)
        if request_id is not None:
            where.append("r.id=?")
            params.append(request_id)
        for column, values in filters:
            if column not in REPORT_FILTERS or not values:
                raise ValueError("Unsupported report filter")
            where.append(f"r.{column} IN ({','.join('?' * len(values))})")
            params.extend(values)
        if after is not None:
            where.append(f"(r.created,r.id){'<' if newest_first else '>'}(?,?)")
            params.extend(after)
        capped = limit is None
        params.extend([REPORT_ROW_LIMIT + 1 if limit is None else limit, offset])
        with self.connection() as db:
            records = [
                dict(r)
                for r in db.execute(
                    "SELECT r.*,p.currency FROM requests r JOIN prices p ON "
                    "p.version=r.price_version WHERE "
                    + " AND ".join(where)
                    + (
                        " ORDER BY r.created DESC,r.id DESC"
                        if newest_first
                        else " ORDER BY r.created,r.id"
                    )
                    + " LIMIT ? OFFSET ?",
                    params,
                )
            ]
            if capped and len(records) > REPORT_ROW_LIMIT:
                raise ValueError("Report exceeds 10000 requests; narrow the time window")
            entries: dict[str, list[dict[str, Any]]] = defaultdict(list)
            ids = [row["id"] for row in records]
            for first in range(0, len(ids), 500):
                chunk = ids[first : first + 500]
                for e in db.execute(
                    f"SELECT * FROM entries WHERE request_id IN ({','.join('?' * len(chunk))}) "
                    "ORDER BY request_id,created,id",
                    chunk,
                ):
                    # Older rows can hold scientific notation, and entries are immutable.
                    entry = {**dict(e), "amount": plain(Decimal(e["amount"]))}
                    entries[e["request_id"]].append(entry)
        for row in records:
            found = entries.get(row["id"], [])
            row["retail_amount"] = (
                plain(sum((Decimal(e["amount"]) for e in found), Decimal(0))) if found else None
            )
            if row["billing_status"] == "not_billable" and not found:
                row["retail_amount"] = "0"
            if row["wholesale_amount"] is not None:
                row["wholesale_amount"] = plain(Decimal(row["wholesale_amount"]))
            row["entries"] = found
            row["attempts"] = json.loads(row["attempts"])
            row["wholesale_usage"] = json.loads(row["wholesale_usage"])
            if not principal.permits("admin"):
                for field in (
                    "job_id",
                    "wholesale_status",
                    "wholesale_amount",
                    "wholesale_currency",
                    "wholesale_basis",
                    "attempts",
                    "reconciled",
                    "next_reconcile",
                    "reconcile_failures",
                    "report_pending",
                    "backend",
                    "wholesale_usage",
                    "wholesale_usage_source",
                    "prepaid",
                    "hold",
                ):
                    row.pop(field, None)
        return records
