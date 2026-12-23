"""A real gateway with its fake backend, a real portal, and a stand-in for Resend.

All three answer over HTTP on this computer, so nothing here is sent to anybody.
"""

import json
import re
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import httpx2
import pytest
import uvicorn
from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.app import create_app as create_gateway
from inference_gateway.config import Settings as GatewaySettings
from inference_gateway.core.accounting import Price

from inference_portal.app import create_app
from inference_portal.settings import Settings


@contextmanager
def serving(app, port=0) -> Iterator[int]:
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_config=None, access_log=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        end = time.monotonic() + 10
        while not server.started:
            assert thread.is_alive() and time.monotonic() < end, "The server did not start"
            time.sleep(0.005)
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(10)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Resend:
    """Answers as Resend does, and keeps what it was sent."""

    def __init__(self):
        self.sent, self.keys, self.status, self.delay = [], [], 200, 0.0
        self.arrived = threading.Condition()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                time.sleep(outer.delay)
                failed = {"statusCode": outer.status, "name": "x", "message": f"No: {body['to']}"}
                answer = json.dumps({"id": "e1"} if outer.status == 200 else failed).encode()
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)
                with outer.arrived:
                    outer.sent.append({"path": self.path, **body})
                    outer.keys.append(self.headers["Authorization"])
                    outer.arrived.notify_all()

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/mail"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def wait(self, count: int = 1) -> dict:
        with self.arrived:
            assert self.arrived.wait_for(lambda: len(self.sent) >= count, 5), "No email came"
            return self.sent[count - 1]


@pytest.fixture
def resend():
    fake = Resend()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture(scope="session")
def shared(tmp_path_factory):
    """One gateway for the whole run. Each test makes customers of its own."""
    path = str(tmp_path_factory.mktemp("gateway") / "gateway.db")
    app = create_gateway(settings=GatewaySettings(accounting_db=path, admin_port=0))
    ledger = SQLiteLedger(path)
    ledger.set_price(Price("v1", "fake-model", "usd", Decimal(1), Decimal(2)))
    operator = ledger.create_user("Operator", "unlimited")
    keys = {
        scope: ledger.create_key(operator, scope, frozenset({scope}))[1]
        for scope in ("admin", "portal")
    }
    with serving(app) as port:
        yield SimpleNamespace(
            ledger=ledger,
            keys=keys,
            public=f"http://127.0.0.1:{port}",
            private=f"http://127.0.0.1:{app.state.admin_port}",
        )


class Office(SimpleNamespace):
    """The gateway, with two customers of this test's own."""

    count = 0

    def customer(self, name: str):
        Office.count += 1
        email = f"{name.lower()}{Office.count}@example.com"
        user_id = self.ledger.create_user(name, email=email)
        self.ledger.credit(user_id, Decimal(5), "a private note", f"op-{user_id}")
        key_id, secret = self.ledger.create_key(user_id, "first", frozenset({"inference"}))
        return SimpleNamespace(id=user_id, name=name, email=email, key_id=key_id, secret=secret)

    def buy(self, customer) -> None:
        body = {"model": "fake-model", "messages": [{"role": "user", "content": "hi"}]}
        headers = {"Authorization": f"Bearer {customer.secret}"}
        answer = httpx2.post(self.public + "/v1/chat/completions", json=body, headers=headers)
        assert answer.status_code == 200


@pytest.fixture
def office(shared):
    office = Office(**vars(shared))
    office.ann, office.bob = office.customer("Ann"), office.customer("Bob")
    return office


class Portal:
    """A running portal, and browsers to visit it with."""

    def __init__(self, settings: Settings, resend: Resend):
        self.settings, self.resend, self.browsers = settings, resend, []

    def browser(self) -> httpx2.Client:
        client = httpx2.Client(
            base_url=self.settings.public_url, headers={"Origin": self.settings.public_url}
        )
        self.browsers.append(client)
        return client

    def ask(self, browser: httpx2.Client, email: str) -> str:
        """Asks for a code, and reads it from the email."""
        before = len(self.resend.sent)
        assert browser.post("/api/sign-in/code", json={"email": email}).status_code == 202
        return re.findall(r"\b[0-9]{6}\b", self.resend.wait(before + 1)["text"])[0]

    def signed_in(self, email: str) -> httpx2.Client:
        browser = self.browser()
        answer = browser.post("/api/sign-in", json={"code": self.ask(browser, email)})
        assert answer.status_code == 200, answer.text
        return browser


@pytest.fixture
def site(tmp_path):
    root = tmp_path / "site"
    (root / "assets").mkdir(parents=True)
    (root / "models").mkdir()
    (root / "index.html").write_text("the app")
    (root / "models" / "index.html").write_text("the models")
    (root / "assets" / "app-1a2b.js").write_text("1")
    (tmp_path / "secret.txt").write_text("outside")
    return root


@pytest.fixture
def portals(office, resend, tmp_path, site):
    """Starts portals: `portals("staff")`, or `portals("customer", gateway_url=...)`."""
    with_exit = []

    def start(kind: str, **changes) -> Portal:
        port = free_port()
        values = {
            "kind": kind,
            "public_url": f"http://127.0.0.1:{port}",
            "gateway_url": office.private,
            "gateway_key": office.keys["admin" if kind == "staff" else "portal"],
            "email_from": "Relaywell <codes@example.org>",
            "resend_key": "re_secret",
            "resend_url": resend.url,
            "staff": frozenset({"zoe@example.com", "yan@example.com"}),
            "database": str(tmp_path / f"{kind}-{port}.db"),
            "site": site,
            **changes,
        }
        settings = Settings(**values)
        running = serving(create_app(settings), port)
        running.__enter__()
        portal = Portal(settings, resend)
        with_exit.append((running, portal))
        return portal

    yield start
    for running, portal in with_exit:
        for browser in portal.browsers:
            browser.close()
        running.__exit__(None, None, None)


@pytest.fixture
def staff(portals):
    return portals("staff")


@pytest.fixture
def customers(portals):
    return portals("customer")


@pytest.fixture
def clock(monkeypatch):
    """Moves the portal's own time forward."""
    moved = SimpleNamespace(by=0.0)
    now = SimpleNamespace(time=lambda: time.time() + moved.by)
    monkeypatch.setattr("inference_portal.store.time", now)
    return moved
