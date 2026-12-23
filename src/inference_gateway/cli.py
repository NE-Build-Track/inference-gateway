"""Local administrative CLI. Database access is the administrative trust boundary."""

import argparse
import json
import os
import sqlite3
from contextlib import AbstractContextManager, nullcontext
from decimal import Decimal, InvalidOperation
from typing import Any

from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.core.accounting import DEFAULT_HOLD, Price


def _recorded(ledger: SQLiteLedger, args: argparse.Namespace) -> AbstractContextManager[None]:
    """Logs a change under the action name the admin API gives it. Reading logs nothing."""
    area, action = args.area, getattr(args, "action", None)
    detail: dict[str, Any] = {}
    match area, action:
        case "users", "create":
            name, target = "user.create", None
        case "users", "disable":
            name, target, detail = "user.change", args.user_id, {"disabled": True}
        case "users", "billing":
            name, target, detail = "user.change", args.user_id, {"billing": args.billing}
        case "users", "email":
            detail = {"email": "changed" if args.email else "removed"}
            name, target = "user.change", args.user_id
        case "credits", "add":
            detail = {"amount": args.amount, "operation_id": args.operation_id}
            name, target = "credit.add", args.user_id
        case "keys", "create":
            detail = {"user_id": args.user_id, "scopes": sorted(args.scopes.split(","))}
            name, target = "key.create", None
        case "keys", ("revoke" | "rotate"):
            name, target = f"key.{action}", args.key_id
        case "prices", "set":
            name, target, detail = "price.set", args.version, {"model": args.model}
        case "prices", "retire":
            name, target = "price.retire", args.version
        case "adjust", _:
            detail = {"amount": args.amount, "operation_id": args.operation_id}
            name, target = "request.adjust", args.request_id
        case "accounting", "retry":
            name, target = "request.reconcile", args.request_id
        case _:
            return nullcontext()
    return ledger.recorded("cli", name, target, detail)


def _run(ledger: SQLiteLedger, args: argparse.Namespace) -> Any:
    result: Any = {"ok": True}
    if args.area == "users":
        if args.action == "create":
            result = {
                "user_id": ledger.create_user(
                    args.name,
                    "unlimited" if args.unlimited else "prepaid",
                    args.currency,
                    args.email,
                )
            }
        elif args.action == "list":
            result = ledger.users()
        elif args.action == "balance":
            result = ledger.balance(args.user_id)
        elif args.action == "billing":
            ledger.set_billing(args.user_id, args.billing)
        elif args.action == "email":
            ledger.update_user(args.user_id, email=args.email)
        else:
            ledger.disable_user(args.user_id)
    elif args.area == "credits":
        if args.action == "list":
            result = ledger.credits(args.user_id)
        else:
            ledger.credit(args.user_id, Decimal(args.amount), args.reason, args.operation_id)
            result = ledger.balance(args.user_id)
    elif args.area == "keys":
        if args.action == "create":
            kid, secret = ledger.create_key(
                args.user_id, args.name, frozenset(args.scopes.split(",")), args.expires
            )
            result = {"key_id": kid, "secret": secret}
        elif args.action == "rotate":
            kid, secret = ledger.rotate_key(args.key_id)
            result = {"key_id": kid, "secret": secret}
        elif args.action == "list":
            result = ledger.keys(args.user_id)
        else:
            ledger.revoke_key(args.key_id)
    elif args.area == "prices":
        if args.action == "list":
            result = ledger.prices()
        elif args.action == "retire":
            ledger.retire_price(args.version)
        else:
            ledger.set_price(
                Price.by_minute(
                    args.version,
                    args.model,
                    args.currency,
                    Decimal(args.per_minute),
                    DEFAULT_HOLD if args.hold is None else Decimal(args.hold),
                )
                if args.per_minute is not None
                else Price.by_character(
                    args.version, args.model, args.currency, Decimal(args.per_million_characters)
                )
                if args.per_million_characters is not None
                else Price.by_image(
                    args.version, args.model, args.currency, Decimal(args.per_image)
                )
                if args.per_image is not None
                else Price(
                    args.version,
                    args.model,
                    args.currency,
                    Decimal(args.input_per_million),
                    Decimal(args.output_per_million),
                    Decimal(args.cached_input_per_million)
                    if args.cached_input_per_million is not None
                    else None,
                    hold=DEFAULT_HOLD if args.hold is None else Decimal(args.hold),
                )
            )
    elif args.area == "accounting":
        ledger.retry_reconciliation(args.request_id)
    else:
        ledger.adjustment(args.request_id, Decimal(args.amount), args.reason, args.operation_id)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Gateway user, API key and retail accounting administration"
    )
    parser.add_argument("--db", default=os.getenv("GATEWAY_ACCOUNTING_DB"))
    areas = parser.add_subparsers(dest="area", required=True)
    users = areas.add_parser("users").add_subparsers(dest="action", required=True)
    user = users.add_parser("create")
    user.add_argument("name")
    user.add_argument("--unlimited", action="store_true", help="Bill later: no balance is checked")
    user.add_argument("--currency", default="usd")
    user.add_argument("--email", help="Where they get codes to sign in to the portal")
    users.add_parser("list")
    users.add_parser("disable").add_argument("user_id")
    users.add_parser("balance").add_argument("user_id")
    email = users.add_parser("email", help="Change a user's address, or remove it")
    email.add_argument("user_id")
    email.add_argument("email", nargs="?", default="")
    billing = users.add_parser("billing")
    billing.add_argument("user_id")
    billing.add_argument("billing", choices=["prepaid", "unlimited"])
    credits = areas.add_parser("credits").add_subparsers(dest="action", required=True)
    credits.add_parser("list").add_argument("user_id")
    credit = credits.add_parser("add")
    credit.add_argument("user_id")
    credit.add_argument("amount", help="Negative to correct an earlier credit")
    credit.add_argument("--reason", required=True)
    credit.add_argument("--operation-id", required=True, help="Repeating one adds nothing")
    keys = areas.add_parser("keys").add_subparsers(dest="action", required=True)
    create = keys.add_parser("create")
    create.add_argument("user_id")
    create.add_argument("--name", default="default")
    create.add_argument("--scopes", default="inference")
    create.add_argument("--expires", type=float, help="Expiry as UTC Unix seconds")
    keys.add_parser("list").add_argument("--user-id")
    keys.add_parser("revoke").add_argument("key_id")
    keys.add_parser("rotate").add_argument("key_id")
    prices = areas.add_parser("prices").add_subparsers(dest="action", required=True)
    prices.add_parser("list")
    prices.add_parser("retire", help="Stop selling a model at this price").add_argument("version")
    price = prices.add_parser("set")
    for field in ["model", "version"]:
        price.add_argument("--" + field, required=True)
    for field in ["input-per-million", "output-per-million"]:
        price.add_argument("--" + field)
    price.add_argument(
        "--per-minute", help="For a realtime or transcription model, instead of the token rates"
    )
    price.add_argument(
        "--per-million-characters", help="For a speech model, instead of the token rates"
    )
    price.add_argument("--per-image", help="For an image model, instead of the token rates")
    price.add_argument("--currency", default="usd")
    price.add_argument("--cached-input-per-million")
    price.add_argument("--hold", help="What a running request sets aside from a balance")
    adjust = areas.add_parser("adjust")
    for field in ["request-id", "amount", "reason", "operation-id"]:
        adjust.add_argument("--" + field, required=True)
    accounting = areas.add_parser("accounting").add_subparsers(dest="action", required=True)
    accounting.add_parser("retry").add_argument("request_id")
    args = parser.parse_args()
    if not args.db:
        parser.error("Set GATEWAY_ACCOUNTING_DB or --db")
    if args.area == "prices" and args.action == "set":
        tokens = (args.input_per_million, args.output_per_million)
        whole = (args.per_million_characters, args.per_image)  # Known before the request starts.
        replaced = [r for r in (args.per_minute, *whole) if r is not None]
        if not replaced and None in tokens:
            parser.error(
                "Give --input-per-million and --output-per-million, --per-minute, "
                "--per-million-characters or --per-image"
            )
        others = (*tokens, args.cached_input_per_million)
        if args.hold is not None and whole != (None, None):
            parser.error("Speech and images hold their whole charge, so they take no --hold")
        if len(replaced) > 1 or (replaced and others != (None,) * 3):
            parser.error(
                "--per-minute, --per-million-characters or --per-image replaces the token rates"
            )
    try:
        ledger = SQLiteLedger(args.db)
        with _recorded(ledger, args):
            result = _run(ledger, args)
        print(json.dumps(result))
    except (ValueError, sqlite3.Error, InvalidOperation):
        parser.exit(
            2,
            "Invalid operation; check IDs, scopes, prices and database permissions.\n",
        )


if __name__ == "__main__":
    main()
