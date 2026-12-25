"""Signing in: who gets a code, what a code is good for, and when access ends."""

import hashlib
import hmac
import json
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx2
import pytest

from inference_portal.store import CODE_SECONDS, Store

SAME = {"ok": True}


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 10**6:06}"


def test_a_customer_signs_in_with_the_code_from_the_email(customers, office, resend):
    browser = customers.browser()
    assert browser.get("/api/session").status_code == 401
    code = customers.ask(browser, f" {office.ann.email.upper()} ")
    (email,) = resend.sent
    assert (email["path"], email["to"], email["from"]) == (
        "/mail/emails",
        [office.ann.email],
        "Relaywell <codes@example.org>",
    )
    assert resend.keys == ["Bearer re_secret"]
    assert code in email["html"] and code not in email["subject"]
    answer = browser.post("/api/sign-in", json={"code": code})
    assert answer.json() == {"email": office.ann.email, "name": "Ann"}
    seen = browser.get("/api/session")
    assert seen.json() == answer.json() and seen.headers["cache-control"] == "no-store"


def test_staff_sign_in_only_from_the_list(staff, office, resend):
    browser = staff.signed_in("zoe@example.com")
    assert browser.get("/api/session").json() == {"email": "zoe@example.com", "name": None}
    # A customer of the gateway isn't staff.
    assert (
        staff.browser().post("/api/sign-in/code", json={"email": office.ann.email}).json() == SAME
    )
    time.sleep(0.2)
    assert len(resend.sent) == 1


@pytest.mark.parametrize("kind", ["staff", "customer"])
def test_an_unknown_address_gets_the_same_answer_as_fast(portals, office, resend, kind):
    portal = portals(kind)
    known = "zoe@example.com" if kind == "staff" else office.ann.email
    resend.delay, took, answers = 0.5, [], []
    for email in (known, "nobody@example.com"):
        browser = portal.browser()
        browser.get("/healthz")
        started = time.monotonic()
        answers.append(browser.post("/api/sign-in/code", json={"email": email}))
        browser.get("/healthz")  # On the same connection, which must not be held back either.
        took.append(time.monotonic() - started)
    first, second = answers
    assert first.status_code == second.status_code == 202 and first.content == second.content
    cookies = [re.sub("=[^;]+;", "=;", a.headers["set-cookie"], count=1) for a in answers]
    assert first.headers.keys() == second.headers.keys() and cookies[0] == cookies[1]
    assert max(took) < 0.4, took
    resend.wait()
    # Nor does a wrong code tell them apart.
    guesses = [b.post("/api/sign-in", json={"code": "000000"}) for b in portal.browsers]
    assert guesses[0].content == guesses[1].content and guesses[0].status_code == 400
    assert [m["to"] for m in resend.sent] == [[known]]


def test_a_code_works_once(customers, office):
    browser = customers.browser()
    code = customers.ask(browser, office.ann.email)
    asked = httpx2.Cookies(browser.cookies)
    assert browser.post("/api/sign-in", json={"code": code}).status_code == 200
    browser.cookies = asked
    assert browser.post("/api/sign-in", json={"code": code}).status_code == 400


def test_a_code_works_only_in_the_browser_that_asked(customers, office):
    asked, other = customers.browser(), customers.browser()
    code = customers.ask(asked, office.ann.email)
    for _ in range(5):  # Nor do its guesses use up Ann's tries.
        assert other.post("/api/sign-in", json={"code": code}).status_code == 400
    customers.ask(other, office.bob.email)  # A browser with a code of its own can't use Ann's.
    assert other.post("/api/sign-in", json={"code": code}).status_code == 400
    assert asked.post("/api/sign-in", json={"code": code}).json()["name"] == "Ann"


def test_a_new_code_ends_the_old_one(customers, office):
    first, second = customers.browser(), customers.browser()
    old = customers.ask(first, office.ann.email)
    new = customers.ask(second, office.ann.email)
    assert first.post("/api/sign-in", json={"code": old}).status_code == 400
    assert second.post("/api/sign-in", json={"code": new}).status_code == 200


def test_a_code_ends_after_ten_minutes(customers, office, clock):
    browser = customers.browser()
    code = customers.ask(browser, office.ann.email)
    clock.by = CODE_SECONDS + 1
    assert browser.post("/api/sign-in", json={"code": code}).status_code == 400


def test_a_code_ends_after_five_wrong_guesses(customers, office):
    browser = customers.browser()
    code = customers.ask(browser, office.ann.email)
    for _ in range(5):
        assert browser.post("/api/sign-in", json={"code": wrong(code)}).status_code == 400
    assert browser.post("/api/sign-in", json={"code": code}).status_code == 400
    again = customers.ask(browser, office.ann.email)
    for _ in range(4):
        browser.post("/api/sign-in", json={"code": wrong(again)})
    assert browser.post("/api/sign-in", json={"code": again}).status_code == 200


def test_guesses_sent_at_once_are_all_counted(tmp_path):
    store = Store(str(tmp_path / "portal.db"))
    code = store.new_code("ann@example.com", "browser")
    guesses = [wrong(code)] * 20
    with ThreadPoolExecutor(20) as pool:
        assert set(pool.map(lambda g: store.use_code("browser", g), guesses)) == {None}
    with closing(sqlite3.connect(store.path)) as db:
        assert db.execute("SELECT tries FROM codes").fetchone() == (5,)
    code = store.new_code("ann@example.com", "browser")
    with ThreadPoolExecutor(5) as pool:
        used = list(pool.map(lambda _: store.use_code("browser", code), range(5)))
    assert sorted(used, key=str) == [None] * 4 + ["ann@example.com"]


def test_one_address_gets_five_codes_an_hour_known_or_not(customers, office, resend, clock):
    for email in (office.ann.email, "nobody@example.com"):
        browser = customers.browser()
        asked = [browser.post("/api/sign-in/code", json={"email": email}) for _ in range(6)]
        assert [a.status_code for a in asked] == [202] * 5 + [429]
    assert browser.post("/api/sign-in/code", json={"email": office.bob.email}).status_code == 202
    clock.by = 3601
    assert browser.post("/api/sign-in/code", json={"email": office.ann.email}).status_code == 202
    resend.wait(7)
    assert len(resend.sent) == 7


def test_one_network_address_can_ask_only_so_often(customers, resend):
    browser = customers.browser()
    asked = [
        browser.post("/api/sign-in/code", json={"email": f"n{i}@example.com"}).status_code
        for i in range(21)
    ]
    assert asked == [202] * 20 + [429] and resend.sent == []


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/sign-in/code", {"email": "nowhere"}),
        ("/api/sign-in/code", {"email": "a@example.com,b@example.com"}),
        ("/api/sign-in/code", {"email": "a@example.com\nBcc: b@example.com"}),
        ("/api/sign-in/code", {}),
        ("/api/sign-in", {"code": "12345"}),
        ("/api/sign-in", {"code": "abcdef"}),
        ("/api/sign-in", {"code": "123456", "email": "ann@example.com"}),
    ],
)
def test_what_is_not_an_address_or_a_code_is_refused(customers, resend, path, body):
    answer = customers.browser().post(path, json=body)
    assert answer.status_code == 400 and answer.json()["error"]["type"] == "invalid_request_error"
    for value in body.values():
        assert value not in answer.text
    assert resend.sent == []


def test_sign_out_ends_the_session_itself(customers, office):
    browser = customers.signed_in(office.ann.email)
    kept = httpx2.Cookies(browser.cookies)
    assert browser.post("/api/sign-out").json() == SAME
    assert browser.get("/api/session").status_code == 401
    browser.cookies = kept
    assert browser.get("/api/session").status_code == 401


@pytest.mark.parametrize(("kind", "hours"), [("staff", 12), ("customer", 7 * 24)])
def test_a_session_ends(portals, office, clock, kind, hours):
    portal = portals(kind)
    browser = portal.signed_in("zoe@example.com" if kind == "staff" else office.ann.email)
    clock.by = hours * 3600 - 60
    assert browser.get("/api/session").status_code == 200
    clock.by = hours * 3600 + 1
    assert browser.get("/api/session").status_code == 401


def test_a_disabled_customer_loses_access_at_once(customers, office):
    browser = customers.signed_in(office.ann.email)
    waiting = customers.browser()
    code = customers.ask(waiting, office.ann.email)
    office.ledger.update_user(office.ann.id, disabled=True)
    assert browser.get("/api/balance").status_code == 401
    assert waiting.post("/api/sign-in", json={"code": code}).status_code == 400
    office.ledger.update_user(office.ann.id, disabled=False)
    assert browser.get("/api/balance").status_code == 401  # It ended, and isn't only hidden.


def test_whoever_had_an_address_before_loses_access(customers, office):
    browser = customers.signed_in(office.ann.email)
    office.ledger.update_user(office.ann.id, email="new-" + office.ann.email)
    assert browser.get("/api/balance").status_code == 401


def test_staff_taken_off_the_list_lose_access(portals, office):
    before = portals("staff")
    browser = before.signed_in("yan@example.com")
    waiting = before.browser()
    code = before.ask(waiting, "yan@example.com")
    after = portals(
        "staff", staff=frozenset({"zoe@example.com"}), database=before.settings.database
    )
    for old, path, body in ((browser, "/api/users", None), (waiting, "/api/sign-in", code)):
        visitor = after.browser()
        visitor.cookies = old.cookies
        answer = visitor.post(path, json={"code": body}) if body else visitor.get(path)
        assert answer.status_code == (400 if body else 401)


def test_nothing_in_the_database_signs_anyone_in(customers, office):
    browser, waiting = customers.signed_in(office.ann.email), customers.browser()
    code = customers.ask(waiting, office.bob.email)
    with closing(sqlite3.connect(customers.settings.database)) as db:
        kept = "\n".join(db.iterdump())
    secrets = [*browser.cookies.values(), *waiting.cookies.values(), code]
    assert len(secrets) == 3 and not [s for s in secrets if s in kept]
    with closing(sqlite3.connect(customers.settings.database)) as db:
        (digest,) = db.execute("SELECT digest FROM codes").fetchone()
        (browser_hash,) = db.execute("SELECT browser FROM codes").fetchone()
    # Trying all the codes against what is kept finds nothing without the browser's own secret.
    for key in (b"", browser_hash.encode()):
        assert hmac.new(key, code.encode(), hashlib.sha256).hexdigest() != digest
    assert hashlib.sha256(code.encode()).hexdigest() != digest


def test_a_failed_email_is_logged_without_the_address(customers, office, resend, caplog):
    resend.status = 422
    browser = customers.browser()
    assert browser.post("/api/sign-in/code", json={"email": office.ann.email}).json() == SAME
    resend.wait()
    end = time.monotonic() + 3
    while not caplog.records and time.monotonic() < end:
        time.sleep(0.01)
    (record,) = [r for r in caplog.records if r.name == "inference_portal"]
    assert json.loads(record.message)["event"] == "email_failed"
    assert office.ann.email not in caplog.text and "re_secret" not in caplog.text


def test_the_cookies_of_a_public_site_are_safe(portals, office, resend):
    portal = portals("customer", public_url="https://portal.example.com")
    port = portal.settings.database.rsplit("-", 1)[1].removesuffix(".db")
    site = {"Origin": "https://portal.example.com"}
    with httpx2.Client(base_url=f"http://127.0.0.1:{port}", headers=site) as c:
        asked = c.post("/api/sign-in/code", json={"email": office.ann.email})
        code = re.findall(r"\b[0-9]{6}\b", resend.wait()["text"])[0]
        browser = asked.headers["set-cookie"].split(";")[0]
        signed = c.post("/api/sign-in", json={"code": code}, headers={"Cookie": browser})
    for cookie in (asked.headers["set-cookie"], *signed.headers.get_list("set-cookie")):
        name, _, rest = cookie.partition("=")
        assert name.startswith("__Host-customer-")
        for part in ("Secure", "HttpOnly", "SameSite=strict", "Path=/"):
            assert part in rest, cookie
        assert "Domain" not in rest
    assert signed.status_code == 200
    assert "max-age" in signed.headers["strict-transport-security"]
