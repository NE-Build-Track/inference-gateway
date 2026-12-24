"""Runs a gateway, both portals and a stand-in for Resend on this computer, to try the pages.

    uv run python scripts/local.py

Nothing leaves the computer. The gateway is real and sells mock models, which cost nothing and
answer in every endpoint's own form. Each email is printed here instead of being sent. Everything
is thrown away at the end.
"""

import asyncio
import os
import re
import signal
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "tests"), str(HERE.parents[1] / "live-runner" / "mock")]

from inference_gateway.adapters.ledger import SQLiteLedger  # noqa: E402
from inference_gateway.app import create_app as create_gateway  # noqa: E402
from inference_gateway.config import Settings as GatewaySettings  # noqa: E402
from network import PRICES, served, supplied  # noqa: E402
from stand_ins import Resend  # noqa: E402

from inference_portal.app import create_app  # noqa: E402
from inference_portal.settings import Settings  # noqa: E402

# Four in a row. Another first one lets two copies run side by side.
STAFF_PORT = int(os.environ.get("LOCAL_PORT", "18102"))
CUSTOMER_PORT, MAIL, GATEWAY = STAFF_PORT + 1, STAFF_PORT + 2, STAFF_PORT + 3
WORD_SECONDS = float(
    os.environ.get("LOCAL_WORD_SECONDS", "0.04")
)  # So that words are seen to arrive.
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
    *(f"{n}-{b}" for n in "abcdefghijklmno" for b in BROWSERS),
)


def seed(path: str) -> dict[str, str]:
    ledger = SQLiteLedger(path)
    for price in PRICES:
        ledger.set_price(price)
    operator = ledger.create_user("Operator", "unlimited")
    for name in CUSTOMERS:
        user = ledger.create_user(name.title(), email=f"{name}@example.com")
        ledger.credit(user, Decimal(5), "A first credit", f"first-{user}")
    return {
        kind: ledger.create_key(operator, f"{kind} portal", frozenset({scope}))[1]
        for kind, scope in (("staff", "admin"), ("customer", "portal"))
    }


async def show_emails(resend: Resend) -> None:
    seen = 0
    while True:
        for email in resend.sent[seen:]:
            code = re.findall(r"\b[0-9]{6}\b", email["text"])
            print(f"email to {email['to'][0]}: {code[0] if code else email['subject']}", flush=True)
            seen += 1
        await asyncio.sleep(0.1)


async def main() -> None:
    stop = asyncio.Event()
    for sent in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sent, stop.set)
    resend = Resend(MAIL)
    with tempfile.TemporaryDirectory() as folder:
        path = f"{folder}/gateway.db"
        keys = seed(path)
        async with supplied(Path(folder), pace=WORD_SECONDS) as supply:
            gateway = create_gateway(
                settings=GatewaySettings(backend="livepeer", accounting_db=path, admin_port=0),
                **supply.gateway,
            )

            def portal(kind: str, port: int):
                return create_app(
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
                        gateway_api_url=f"http://127.0.0.1:{GATEWAY}",
                        customer_url=f"http://localhost:{CUSTOMER_PORT}",
                    )
                )

            async with (
                served(gateway, GATEWAY),
                served(portal("staff", STAFF_PORT), STAFF_PORT),
                served(portal("customer", CUSTOMER_PORT), CUSTOMER_PORT),
            ):
                print(f"staff:    http://localhost:{STAFF_PORT}     sign in as zoe@example.com")
                print(f"customer: http://localhost:{CUSTOMER_PORT}     sign in as ann@example.com")
                print(f"gateway:  http://127.0.0.1:{GATEWAY}/v1     for an SDK, with a key")
                print("Codes appear below. Ctrl+C stops everything.", flush=True)
                printing = asyncio.create_task(show_emails(resend))
                await stop.wait()
                printing.cancel()


if __name__ == "__main__":
    asyncio.run(main())
