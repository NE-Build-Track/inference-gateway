"""Runs a gateway, both portals and a stand-in for Resend on this computer, to try the pages.

    uv run python scripts/local.py

Nothing leaves the computer: the gateway answers with its fake backend, and each email is printed
here instead of being sent. Everything is thrown away at the end.
"""

import re
import signal
import sys
import tempfile
import threading
import time
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tests"))

from inference_gateway.adapters.ledger import SQLiteLedger  # noqa: E402
from inference_gateway.app import create_app as create_gateway  # noqa: E402
from inference_gateway.config import Settings as GatewaySettings  # noqa: E402
from inference_gateway.core.accounting import Price  # noqa: E402
from stand_ins import Resend, serving  # noqa: E402

from inference_portal.app import create_app  # noqa: E402
from inference_portal.settings import Settings  # noqa: E402

PORTS = {"staff": 18102, "customer": 18103}
MAIL, GATEWAY = 18104, 18105
BROWSERS = ("chromium", "firefox", "webkit")
STAFF = (
    "zoe",
    *(
        f"{n}-{b}"
        for n in ("staff-a", "staff-b", "staff-c", "staff-d", "staff-e")
        for b in BROWSERS
    ),
)
CUSTOMERS = (
    "ann",
    "bob",
    *(f"{n}-{b}" for n in "abcdefg" for b in BROWSERS),
)


def seed(path: str) -> dict[str, str]:
    ledger = SQLiteLedger(path)
    ledger.set_price(Price("v1", "fake-model", "usd", Decimal(1), Decimal(2)))
    operator = ledger.create_user("Operator", "unlimited")
    for name in CUSTOMERS:
        user = ledger.create_user(name.title(), email=f"{name}@example.com")
        ledger.credit(user, Decimal(5), "A first credit", f"first-{user}")
    return {
        kind: ledger.create_key(operator, f"{kind} portal", frozenset({scope}))[1]
        for kind, scope in (("staff", "admin"), ("customer", "portal"))
    }


def show_emails(resend: Resend) -> None:
    seen = 0
    while True:
        for email in resend.sent[seen:]:
            code = re.findall(r"\b[0-9]{6}\b", email["text"])
            print(f"email to {email['to'][0]}: {code[0] if code else email['subject']}", flush=True)
            seen += 1
        time.sleep(0.1)


def main() -> None:
    stop = threading.Event()
    for sent in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sent, lambda *_: stop.set())
    resend = Resend(MAIL)
    with tempfile.TemporaryDirectory() as folder:
        keys = seed(f"{folder}/gateway.db")
        gateway = create_gateway(
            settings=GatewaySettings(accounting_db=f"{folder}/gateway.db", admin_port=0)
        )
        with serving(gateway, GATEWAY):
            portals = [
                create_app(
                    Settings(
                        kind=kind,
                        public_url=f"http://localhost:{port}",
                        gateway_url=f"http://127.0.0.1:{gateway.state.admin_port}",
                        gateway_key=keys[kind],
                        email_from="Relaywell <codes@example.org>",
                        resend_key="none",
                        resend_url=resend.url,
                        staff=frozenset(f"{name}@example.com" for name in STAFF),
                        database=f"{folder}/{kind}.db",
                        site=HERE.parent / "web" / "dist" / kind,
                        api_url=f"http://127.0.0.1:{GATEWAY}",
                        customer_url=f"http://localhost:{PORTS['customer']}",
                    )
                )
                for kind, port in PORTS.items()
            ]
            with serving(portals[0], PORTS["staff"]), serving(portals[1], PORTS["customer"]):
                print(f"staff:    http://localhost:{PORTS['staff']}     sign in as zoe@example.com")
                print(
                    f"customer: http://localhost:{PORTS['customer']}     sign in as ann@example.com"
                )
                print(f"gateway:  http://127.0.0.1:{GATEWAY}/v1     for an SDK, with a key")
                print("Codes appear below. Ctrl+C stops everything.", flush=True)
                threading.Thread(target=show_emails, args=(resend,), daemon=True).start()
                stop.wait()


if __name__ == "__main__":
    main()
