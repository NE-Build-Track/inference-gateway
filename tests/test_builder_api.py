"""Builder Core's own API on the private port: what is served, to whom, and what stays closed."""

import asyncio
import json
import os
import sys
from decimal import Decimal

import httpx2
from livepeer_builder import EngineSupply
from livepeer_builder.http.app import create_app as whole_builder_app
from livepeer_builder.testing import (
    FakeAllocationManager,
    ScriptedStreamTransport,
    StreamScript,
    make_engine,
    runner,
)
from runner_helpers import runner_metadata

from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.app import create_app
from inference_gateway.backends.builder_api import OPEN, builder_api
from inference_gateway.config import LivepeerSettings, ModelRoute, Settings
from inference_gateway.core.accounting import Price
from inference_gateway.runtime import allot_actor

ANSWER = b'{"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":3}}'
CLOSED = {
    "POST /v1/jobs",
    "POST /v1/jobs/{job_id}/usage",
    "GET /v1/jobs/{job_id}/result",
    "POST /v1/sessions",
    *(
        f"{method} /v1/sessions/{{session_id}}/app/{{path:path}}"
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE")
    ),
}


def named(app):
    return {
        f"{method} {route.path}"
        for route in app.routes
        if route.path.startswith("/v1/")
        for method in getattr(route, "methods", None) or ()
    }


async def test_every_builder_route_is_open_or_closed_on_purpose():
    """An upgrade that adds a route fails here, until someone decides which it is."""
    async with make_engine() as engine:
        assert named(whole_builder_app(engine, manage_lifecycle=False)) == OPEN | CLOSED
        served = builder_api(engine)
        assert named(served) == OPEN and len(served.routes) == len(OPEN)


async def test_the_private_port_serves_the_running_engine(tmp_path):
    ledger = SQLiteLedger(str(tmp_path / "retail.db"))
    ledger.set_price(Price("v1", "m", "usd", Decimal(1), Decimal(2)))
    user = ledger.create_user("Operator", "unlimited")
    _, gateway_key = ledger.create_key(user, "k", frozenset({"admin"}))
    url = f"sqlite+aiosqlite:///{tmp_path / 'engine.db'}"
    chat = runner(
        "chat",
        metadata=runner_metadata("m", ("chat_completions",)),
        orchestrator_url="https://orch",
        capacity_available=1,
    )
    script = StreamScript([ANSWER], content_type="application/json")
    grants = FakeAllocationManager()
    grants.add_grant("acme")  # Not `default`, the first key's tenant: a live grant never is.
    supply = EngineSupply(
        transport=ScriptedStreamTransport(opens=[script]), allocation_manager=grants
    )
    async with make_engine(runners=[chat], supply=supply, database_url=url) as engine:
        await allot_actor(engine, LivepeerSettings(tenant_id="acme", allotment_usd=Decimal(5)))

        async def factory(_):
            return engine

        app = create_app(
            settings=Settings(backend="livepeer", accounting_db=ledger.path, admin_port=0),
            engine_factory=factory,
            livepeer_settings=LivepeerSettings(
                tenant_id="acme",
                routes=(ModelRoute(name="m", app="chat"),),
            ),
        )
        async with app.router.lifespan_context(app):
            key = await first_builder_key(url)
            port = app.state.admin_port
            headers = {"Authorization": "Bearer " + key}
            async with (
                httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers=headers) as private,
                httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=app), base_url="http://t", headers=headers
                ) as public,
            ):
                who = await private.get("/builder/v1/me")
                assert who.status_code == 200 and "clearinghouse_admin" in who.text
                for path in ("/v1/jobs", "/v1/runners?app=chat", "/v1/costs/summary", "/v1/keys"):
                    assert (await private.get("/builder" + path)).status_code == 200, path
                    assert (await public.get("/builder" + path)).status_code == 404, path
                for wrong in ("", "Bearer " + gateway_key):
                    sent = {"Authorization": wrong}
                    refused = await private.get("/builder/v1/jobs", headers=sent)
                    assert refused.status_code == 401
                # The engine's key is not the gateway's, either.
                assert (await private.get("/admin/users")).status_code == 401
                for route in CLOSED:
                    method, path = route.split(" ")
                    path = path.replace("{path:path}", "x")
                    answer = await private.request(method, "/builder" + path, json={})
                    assert answer.status_code in {404, 405}, route
                for path in ("/docs", "/openapi.json", "/readyz", "/livez"):
                    assert (await private.get("/builder" + path)).status_code == 404, path

                # A customer's request leads to its Builder Core job.
                body = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
                sent = {"Authorization": "Bearer " + gateway_key}
                answer = await public.post("/v1/chat/completions", json=body, headers=sent)
                assert answer.status_code == 200, answer.text
                request = "/admin/requests/" + answer.headers["x-request-id"]
                job_id = (await private.get(request, headers=sent)).json()["job_id"]
                job = await private.get("/builder/v1/jobs/" + job_id)
                assert job.status_code == 200 and job.json()["id"] == job_id
                # The first key lists only its own tenant, so it issues one for the gateway's.
                assert (await private.get("/builder/v1/jobs")).json() == []
                wanted = {"kind": "tenant_admin", "tenant_id": "acme", "operation_ref": "ui-1"}
                wanted["actor_id"] = "shared-application"
                issued = (await private.post("/builder/v1/keys", json=wanted)).json()
                private.headers["Authorization"] = "Bearer " + issued["token"]
                jobs = (await private.get("/builder/v1/jobs")).json()
                assert [j["id"] for j in jobs] == [job_id]
                assert (await private.get("/builder/v1/allowance")).status_code == 200


async def first_builder_key(url):
    """As an operator makes it: Builder Core's command, beside the running gateway."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("LPB_")}
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        "import sys; from livepeer_builder.cli import main; sys.exit(main(['bootstrap-admin']))",
        env={**env, "LPB_DATABASE_URL": url},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await asyncio.wait_for(process.communicate(), 30)
    assert process.returncode == 0, err.decode()[-500:]
    return json.loads(out)["token"]
