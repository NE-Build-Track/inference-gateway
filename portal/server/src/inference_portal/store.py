"""Codes and sessions: all that the portal keeps for itself.

Nothing in the file signs anyone in. A session is found by the hash of its token. A code has only a
million values, so its hash is made with the secret of the browser that asked, which isn't kept.
"""

import hashlib
import hmac
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

CODE_SECONDS = 600
CODE_TRIES = 5
HOUR = 3600
CODES_AN_HOUR = 5  # For one email address.
ASKS_AN_HOUR = 20  # From one network address.
SCHEMA_VERSION = 1
SCHEMA = f"""
CREATE TABLE codes(browser TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, digest TEXT NOT NULL,
 expires REAL NOT NULL, tries INTEGER NOT NULL DEFAULT 0);
CREATE TABLE sessions(token TEXT PRIMARY KEY, email TEXT NOT NULL, user_id TEXT,
 expires REAL NOT NULL);
CREATE TABLE asks(who TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX asks_by_who ON asks(who,at);
PRAGMA user_version={SCHEMA_VERSION};
"""


class TooMany(Exception):
    """Too many codes were asked for, by this network address or for this email address."""


@dataclass(frozen=True)
class Session:
    email: str
    user_id: str | None


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _code_hash(browser: str, code: str) -> str:
    return hmac.new(browser.encode(), code.encode(), hashlib.sha256).hexdigest()


class Store:
    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).touch(mode=0o600, exist_ok=True)
        with self._change() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise ValueError(f"Unsupported portal database version {version}")
            if version == 0:
                for statement in SCHEMA.split(";"):
                    db.execute(statement)

    @contextmanager
    def _change(self) -> Iterator[sqlite3.Connection]:
        """One write at a time, so that two guesses can't both be counted as the first."""
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def count_ask(self, email: str, network: str) -> None:
        """Counts a request for a code, whether or not the address is known, or refuses it."""
        now = time.time()
        with self._change() as db:
            db.execute("DELETE FROM asks WHERE at<=?", (now - HOUR,))
            for who, most in ((f"from {network}", ASKS_AN_HOUR), (f"for {email}", CODES_AN_HOUR)):
                asked = db.execute("SELECT count(*) FROM asks WHERE who=?", (who,)).fetchone()[0]
                if asked >= most:
                    raise TooMany
                db.execute("INSERT INTO asks VALUES (?,?)", (who, now))

    def new_code(self, email: str, browser: str) -> str:
        """A code that works once, soon, in this browser. It ends any other for the address."""
        code = f"{secrets.randbelow(10**6):06}"
        with self._change() as db:
            db.execute(
                "DELETE FROM codes WHERE email=? OR browser=? OR expires<=?",
                (email, _hash(browser), time.time()),
            )
            db.execute(
                "INSERT INTO codes(browser,email,digest,expires) VALUES (?,?,?,?)",
                (_hash(browser), email, _code_hash(browser, code), time.time() + CODE_SECONDS),
            )
        return code

    def use_code(self, browser: str, code: str) -> str | None:
        """The address the code was sent to, or None. Each call is one of the tries."""
        with self._change() as db:
            row = db.execute(
                "UPDATE codes SET tries=tries+1 WHERE browser=? AND expires>? AND tries<? "
                "RETURNING email,digest",
                (_hash(browser), time.time(), CODE_TRIES),
            ).fetchone()
            if not row or not hmac.compare_digest(row["digest"], _code_hash(browser, code)):
                return None
            db.execute("DELETE FROM codes WHERE browser=?", (_hash(browser),))
            return str(row["email"])

    def sign_in(self, email: str, user_id: str | None, seconds: int) -> str:
        token, now = secrets.token_urlsafe(32), time.time()
        with self._change() as db:
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?,?)",
                (_hash(token), email, user_id, now + seconds),
            )
        return token

    def session(self, token: str) -> Session | None:
        with self._change() as db:
            row = db.execute(
                "SELECT email,user_id FROM sessions WHERE token=? AND expires>?",
                (_hash(token), time.time()),
            ).fetchone()
        return Session(row["email"], row["user_id"]) if row else None

    def sign_out(self, token: str) -> None:
        with self._change() as db:
            db.execute("DELETE FROM sessions WHERE token=?", (_hash(token),))
