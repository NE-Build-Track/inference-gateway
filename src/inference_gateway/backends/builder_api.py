"""Builder Core's own HTTP API over the embedded engine, for the private port.

Only the routes named here are served, so one that an upgrade adds stays closed until it is named.
Left closed on purpose:

- `POST /v1/jobs`, `POST /v1/sessions` and `/v1/sessions/{session_id}/app/...` run work that no
  customer is charged for.
- `POST /v1/jobs/{job_id}/usage` is the gateway's own call; another count would spoil its books.
- `GET /v1/jobs/{job_id}/result` returns what a model answered.
- The health, schema and documentation routes answer without a key.
"""

from fastapi import FastAPI
from fastapi.routing import APIRoute
from livepeer_builder.api import EngineApi
from livepeer_builder.http.app import create_app

_CLEARINGHOUSE = "/v1/clearinghouse"
# A tenant's own routes, and the same ones with the tenant in the path.
_TENANT = {
    "GET /grant",
    "GET /usage",
    "GET /actors",
    "GET /actors/{actor_id}/allocation",
    "POST /actors/{actor_id}/allocation",
    "POST /actors/{actor_id}/allocation/top-up",
    "POST /actors/{actor_id}/allocation/status",
    "POST /actors/{actor_id}/allocation/revoke",
    "POST /actors/{actor_id}/allocation/rotate-payment-key",
    "GET /keys",
    "POST /keys",
    "GET /keys/{key_id}",
    "POST /keys/{key_id}/rotate",
    "POST /keys/{key_id}/revoke",
}
OPEN = {
    "GET /v1/me",
    "GET /v1/offerings",
    "GET /v1/runners",
    "GET /v1/jobs",
    "GET /v1/jobs/{job_id}",
    "GET /v1/jobs/{job_id}/cost",
    "POST /v1/jobs/{job_id}/cancel",
    "GET /v1/costs/projections",
    "GET /v1/costs/summary",
    "GET /v1/costs/reconciliation",
    "POST /v1/costs/sync",
    "GET /v1/allowance",
    "GET /v1/events",
    "GET /v1/sessions",
    "GET /v1/sessions/{session_id}",
    "POST /v1/sessions/{session_id}/close",
    "GET /v1/keys",
    "POST /v1/keys",
    "GET /v1/keys/{key_id}",
    "POST /v1/keys/{key_id}/rotate",
    "POST /v1/keys/{key_id}/revoke",
    f"GET {_CLEARINGHOUSE}/discovery",
    f"GET {_CLEARINGHOUSE}/wallet",
    f"GET {_CLEARINGHOUSE}/tenants",
    f"POST {_CLEARINGHOUSE}/tenants",
    f"POST {_CLEARINGHOUSE}/tenants/{{tenant_id}}/status",
    f"POST {_CLEARINGHOUSE}/tenants/{{tenant_id}}/grant/top-up",
    *(
        route.replace(" ", " " + prefix)
        for prefix in (_CLEARINGHOUSE, _CLEARINGHOUSE + "/tenants/{tenant_id}")
        for route in _TENANT
    ),
}


def builder_api(engine: EngineApi) -> FastAPI:
    """The gateway starts and stops the engine, so this app does neither."""
    app = create_app(engine, manage_lifecycle=False)
    app.router.routes[:] = [
        route
        for route in app.router.routes
        if isinstance(route, APIRoute)
        and all(f"{method} {route.path}" in OPEN for method in route.methods or ())
    ]
    return app
