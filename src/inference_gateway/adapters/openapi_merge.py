"""The embedded engine's own OpenAPI paths and schemas, merged into the gateway's published schema.

The engine's app is mounted behind this gateway and answers at the root when the fallback is on, so
one Swagger doc should show both surfaces at the paths callers reach them. The mount is a slot that
holds the engine's app only while the engine runs, so the merge happens when a schema is asked for,
not when the app is composed: the gateway's schema is generated once and cached, and the engine's
paths join it then, from whatever app the slot holds at that moment.

The gateway's own paths win: a path both define (``/readyz``) keeps the gateway's operation, because
at the root that is the app that answers. The engine's contribute their schemas under their own
names; a name both use keeps the gateway's, which cannot happen today (the gateway declares no
schemas of its own) and would only rename a model in the doc, never break a caller.
"""

import copy
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI

_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})


def install_merged_openapi(app: FastAPI, engine_app: Callable[[], FastAPI | None]) -> None:
    """Serve the gateway's schema with the engine's paths merged in, for as long as it runs.

    ``engine_app`` returns the mounted engine's app, or None when the engine is not mounted or not
    running. The engine's schema is read fresh per merge, so a gateway composed before its engine
    starts still shows the engine's routes once it does.
    """
    generate = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = generate()
        engine = engine_app()
        if engine is not None:
            _merge(engine.openapi(), schema)
        app.openapi_schema = schema
        return schema

    app.openapi = openapi  # type: ignore[method-assign]


def _merge(engine_schema: dict[str, Any], schema: dict[str, Any]) -> None:
    """The engine's paths beside the gateway's, the gateway's winning a path both define."""
    paths = schema.setdefault("paths", {})
    for path, operations in engine_schema.get("paths", {}).items():
        operation = paths.setdefault(path, {})
        for method, spec in operations.items():
            if method.lower() in _METHODS:
                operation.setdefault(method.lower(), spec)
    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    for name, model in engine_schema.get("components", {}).get("schemas", {}).items():
        schemas.setdefault(name, copy.deepcopy(model))
