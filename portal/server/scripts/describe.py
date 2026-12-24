"""Writes what the browser can call, for its client to be generated from.

    uv run python scripts/describe.py          write the files
    uv run python scripts/describe.py --check  fail if they are out of date

The gateway's part comes from the gateway's own description, so the two can't disagree.
"""

import copy
import json
import re
import sys
import tempfile
from collections.abc import Set
from pathlib import Path
from typing import Any

from inference_gateway.adapters.admin_api import create_admin_app
from inference_gateway.adapters.ledger import SQLiteLedger

from inference_portal.app import create_app
from inference_portal.calls import CALLS
from inference_portal.settings import Kind, Settings

type Described = tuple[dict[str, Any], dict[str, Any]]
HERE = Path(__file__).resolve().parents[2] / "web" / "api"


def used(part: Any, schemas: dict[str, Any], found: dict[str, Any]) -> dict[str, Any]:
    """The schemas that `part` names, and those that they name."""
    for name in re.findall(r'"#/components/schemas/([^"]+)"', json.dumps(part)):
        if name not in found:
            found[name] = schemas[name]
            used(schemas[name], schemas, found)
    return found


def document(title: str, paths: dict[str, Any], schemas: dict[str, Any]) -> dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {"title": title, "version": "1"},
        "paths": paths,
        "components": {"schemas": dict(sorted(used(paths, schemas, {}).items()))},
    }


def of_gateway(kind: Kind, gateway: dict[str, Any], own: Described = ({}, {})) -> dict[str, Any]:
    """What the gateway answers, and with it what only this portal answers itself."""
    paths, schemas = dict(own[0]), own[1]
    for call in CALLS[kind]:
        operation = copy.deepcopy(gateway["paths"][call.gateway][call.method.lower()])
        # The portal adds these two itself, and takes neither from a browser.
        left = [
            p
            for p in operation.pop("parameters", [])
            if p["in"] != "header" and (p["in"] != "path" or f"{{{p['name']}}}" in call.path)
        ]
        if left:
            operation["parameters"] = left
        paths.setdefault(call.path, {})[call.method.lower()] = operation
    return document(
        f"What the {kind} pages can call", paths, gateway["components"]["schemas"] | schemas
    )


def of_portal(kind: Kind, folder: str) -> Described:
    local = "http://localhost"
    settings = Settings(
        kind, local, local, "", "", "", api_url=local if kind == "customer" else None
    )
    app = create_app(Settings(**{**vars(settings), "database": f"{folder}/portal.db"}))
    own = app.openapi()
    listed = {call.path for call in CALLS[kind]}
    paths = {p: v for p, v in own["paths"].items() if p.startswith("/api/") and p not in listed}
    return paths, own["components"]["schemas"]


def without(paths: dict[str, Any], left: Set[str]) -> dict[str, Any]:
    return {path: value for path, value in paths.items() if path not in left}


def descriptions() -> dict[str, str]:
    with tempfile.TemporaryDirectory() as folder:
        gateway = create_admin_app(SQLiteLedger(f"{folder}/gateway.db")).openapi()
        staff, schemas = of_portal("staff", folder)
        customer, more = of_portal("customer", folder)
        both = staff.keys() & customer.keys()
        signing = {p: v for p, v in staff.items() if p in both}
        made = {
            "session": document("Signing in", signing, schemas),
            "staff": of_gateway("staff", gateway, (without(staff, both), schemas)),
            "customer": of_gateway("customer", gateway, (without(customer, both), more)),
        }
    return {name: json.dumps(value, indent=1) + "\n" for name, value in made.items()}


def main() -> None:
    stale = []
    for name, text in descriptions().items():
        file = HERE / f"{name}.json"
        if "--check" in sys.argv:
            if not file.is_file() or file.read_text("utf-8") != text:
                stale.append(file.name)
        else:
            file.write_text(text, "utf-8")
    if stale:
        raise SystemExit(f"Out of date: {', '.join(stale)}. Run scripts/describe.py")


if __name__ == "__main__":
    main()
