import json
from decimal import Decimal

import httpx2
import pytest
from cryptography.fernet import Fernet
from livepeer_builder import ActorContext, BuilderEngine, EngineSupply, JobFailed, JobRequest
from livepeer_builder.testing import (
    FakeAllocationManager,
    FakeEngine,
    ScriptedTransport,
    make_engine,
    runner,
)
from runner_helpers import CHAT, runner_metadata

from inference_gateway.app import Settings, create_app
from inference_gateway.backends.discovery import FilteredDiscovery
from inference_gateway.config import LivepeerSettings, ModelRoute, RealtimeOptions
from inference_gateway.runtime import (
    allot_actor,
    build_engine,
    load_livepeer_settings,
    load_settings,
)


async def test_lifespan_owns_engine_and_readiness():
    app_name = "chat"
    engine = FakeEngine(
        streaming=True, runners=[runner(app_name, metadata=runner_metadata("public", CHAT))]
    )
    options = LivepeerSettings(routes=(ModelRoute(name="public", app=app_name, mode="validated"),))

    async def factory(settings):
        assert settings == options
        return engine

    app = create_app(
        settings=Settings(backend="livepeer"), livepeer_settings=options, engine_factory=factory
    )
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://test"
    ) as c:
        assert (await c.get("/readyz")).status_code == 503
        assert (await c.get("/healthz")).status_code == 200
        async with app.router.lifespan_context(app):
            assert engine.started and not engine.stopped
            assert (await c.get("/readyz")).status_code == 200
        assert engine.stopped
        assert (await c.get("/readyz")).status_code == 503


@pytest.mark.parametrize("fail_start", [False, True])
async def test_startup_failure_closes_engine(fail_start):
    engine = FakeEngine(streaming=fail_start)
    if fail_start:

        async def start():
            raise RuntimeError("fixture startup failure")

        engine.start = start

    async def factory(settings):
        return engine

    app = create_app(
        settings=Settings(backend="livepeer"),
        livepeer_settings=LivepeerSettings(),
        engine_factory=factory,
    )
    with pytest.raises((ValueError, RuntimeError)):
        async with app.router.lifespan_context(app):
            pytest.fail("Startup should fail")
    assert engine.stopped


async def test_empty_discovery_is_not_ready():
    engine = FakeEngine(streaming=True)

    async def factory(settings):
        return engine

    app = create_app(
        settings=Settings(backend="livepeer"),
        livepeer_settings=LivepeerSettings(),
        engine_factory=factory,
    )
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://test"
        ) as c:
            assert (await c.get("/readyz")).status_code == 503


def test_routes_and_limits_from_environment():
    env = {
        "GATEWAY_BACKEND": "livepeer",
        "GATEWAY_API_KEY": "key",
        "GATEWAY_TIMEOUT_SECONDS": "45",
        "GATEWAY_MODEL_ROUTES": json.dumps(
            [
                {"name": "one", "app": "team/one"},
                {"name": "two", "app": "team/two", "mode": "validated", "disable_thinking": False},
            ]
        ),
        "GATEWAY_ACTOR_ID": "actor",
        "GATEWAY_FIRST_BYTE_TIMEOUT_SECONDS": "10",
        "GATEWAY_APPROVED_ORCHESTRATORS": "https://orch.example:443,http://local:8937",
    }
    settings = load_settings(env)
    config = load_livepeer_settings(settings, env)
    assert config.actor_id == "actor" and config.timeout_seconds == 45
    assert config.first_byte_timeout_seconds == 10
    assert config.routes[0].app == "team/one"
    assert not config.routes[1].disable_thinking


def test_the_single_model_settings_name_the_runner_app():
    (default,) = load_livepeer_settings(Settings(), {}).routes
    assert (default.name, default.app) == ("qwen3.8-27b", "blueclaw/chat/qwen3.8-27b")
    env = {"GATEWAY_MODEL_NAME": "other", "GATEWAY_CHAT_APP": "team/other"}
    (named,) = load_livepeer_settings(Settings(), env).routes
    assert (named.name, named.app, named.mode) == ("other", "team/other", "native")


@pytest.mark.parametrize(
    "values",
    [
        {"GATEWAY_MODEL_ROUTES": "{}"},
        {"GATEWAY_MODEL_ROUTES": '[{"name":"a","app":"x"},{"name":"a","app":"x"}]'},
        {"GATEWAY_MODEL_ROUTES": '[{"name":"a","app":"x","typo":true}]'},
        {"GATEWAY_MODEL_ROUTES": '[{"name":"a"}]'},
        # Translation settings do nothing on a pass-through route.
        {"GATEWAY_MODEL_ROUTES": '[{"name":"a","app":"x","disable_thinking":true}]'},
        # v0.3.0's form: a route named a capability.
        {"GATEWAY_MODEL_ROUTES": '[{"name":"a","capability":"chat"}]'},
        {"GATEWAY_MAX_ATTEMPTS": "0"},
        {"GATEWAY_APPROVED_ORCHESTRATORS": "https://user:private-secret@host"},
        {"GATEWAY_IDLE_TIMEOUT_SECONDS": "nan"},
        {"GATEWAY_ALLOTMENT_USD": "-1"},
        {"GATEWAY_ALLOTMENT_USD": "private-secret"},
        {"GATEWAY_ALLOTMENT_USD": "NaN"},
    ],
)
def test_bad_livepeer_configuration_is_sanitized(values):
    with pytest.raises(ValueError) as exc:
        load_livepeer_settings(Settings(), values)
    assert "private-secret" not in str(exc.value)


# A deployment names its grant; `default` is the grant the in-process fakes hold.
ALLOTTED = LivepeerSettings(tenant_id="default", allotment_usd=Decimal(5))


def engine_env(monkeypatch, tmp_path, **changes):
    """A complete live engine configuration; a `None` leaves that variable unset."""
    values = {
        "LPB_DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path}/engine.db",
        "LPB_DISCOVERY_URL": "http://discovery.test:8939/discovery",
        "LPB_SIGNER_URL": "http://signer.test:8937",
        "LPB_BATTERIES_URL": "http://batteries.test:8081",
        "LPB_BATTERIES_TOKEN": "private-secret",
        "LPB_SECRET_KEY": Fernet.generate_key().decode(),
        **changes,
    }
    for name in (
        "LPB_ROLE",
        "LPB_CLEARINGHOUSE_URL",
        "LPB_CLEARINGHOUSE_TOKEN",
        "LPB_CLEARINGHOUSE_TENANT_ID",
        *values,
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in values.items():
        if value is not None:
            monkeypatch.setenv(name, value)


def no_engine(monkeypatch):
    async def unexpected_create(*args, **kwargs):
        pytest.fail("A refused configuration must not open the engine database")

    monkeypatch.setattr(BuilderEngine, "create", unexpected_create)


@pytest.mark.parametrize(
    "changes",
    [
        {"LPB_SIGNER_URL": None},
        {"LPB_BATTERIES_URL": None},
        {"LPB_BATTERIES_TOKEN": None},
        {"LPB_SECRET_KEY": None},
        {"LPB_DATABASE_URL": "sqlite+aiosqlite:///:memory:"},
        {"LPB_SIGNER_URL": "http://user:private-secret@signer.test"},
        # The gateway runs jobs; a payment clearinghouse runs none.
        {"LPB_ROLE": "clearinghouse", "LPB_HTTP_PRIVATE_PORT": "9000"},
        # A work-role engine pays through the clearinghouse and holds no Batteries setting.
        {
            "LPB_ROLE": "work",
            "LPB_BATTERIES_URL": None,
            "LPB_BATTERIES_TOKEN": None,
            "LPB_CLEARINGHOUSE_URL": "https://clearinghouse.test",
            "LPB_CLEARINGHOUSE_TOKEN": "private-secret",
        },
        {
            "LPB_ROLE": "work",
            "LPB_BATTERIES_URL": None,
            "LPB_BATTERIES_TOKEN": None,
            "LPB_CLEARINGHOUSE_TOKEN": "private-secret",
            "LPB_CLEARINGHOUSE_TENANT_ID": "default",
        },
        {
            "LPB_ROLE": "work",
            "LPB_BATTERIES_URL": None,
            "LPB_BATTERIES_TOKEN": None,
            "LPB_CLEARINGHOUSE_URL": "https://clearinghouse.test",
            "LPB_CLEARINGHOUSE_TENANT_ID": "default",
        },
        {
            "LPB_ROLE": "work",
            "LPB_BATTERIES_URL": None,
            "LPB_BATTERIES_TOKEN": None,
            "LPB_CLEARINGHOUSE_URL": "https://clearinghouse.test",
            "LPB_CLEARINGHOUSE_TOKEN": "private-secret",
            "LPB_CLEARINGHOUSE_TENANT_ID": "default",
            "LPB_SIGNER_URL": None,
        },
        {
            "LPB_ROLE": "work",
            "LPB_BATTERIES_URL": None,
            "LPB_BATTERIES_TOKEN": None,
            "LPB_CLEARINGHOUSE_URL": "https://clearinghouse.test",
            "LPB_CLEARINGHOUSE_TOKEN": "private-secret",
            "LPB_CLEARINGHOUSE_TENANT_ID": "default",
            "LPB_SECRET_KEY": None,
        },
    ],
    ids=lambda changes: "+".join(changes),
)
async def test_payment_configuration_fails_without_values_or_secrets_in_error(
    monkeypatch, tmp_path, changes
):
    engine_env(monkeypatch, tmp_path, **changes)
    no_engine(monkeypatch)
    with pytest.raises(ValueError) as exc:
        await build_engine(ALLOTTED)
    assert "private-secret" not in str(exc.value) and "LPB_" in str(exc.value)


async def test_the_removed_shared_allocation_settings_configure_nothing(monkeypatch, tmp_path):
    """Builder Core no longer reads them (its D82): a deployment that still has only the shared
    key is refused for the allotment it lacks, before the engine database is opened."""
    engine_env(monkeypatch, tmp_path)
    monkeypatch.setenv("LPB_ALLOCATION_MODE", "per_application")
    monkeypatch.setenv("LPB_SHARED_PAYMENT_KEY", "private-secret")
    monkeypatch.setenv("LPB_SHARED_ALLOCATION_ID", "fixture-allocation")
    no_engine(monkeypatch)
    with pytest.raises(ValueError, match="GATEWAY_ALLOTMENT_USD") as exc:
        await build_engine(LivepeerSettings())
    assert "private-secret" not in str(exc.value)


def test_tenant_and_allotment_are_read_from_the_environment():
    config = load_livepeer_settings(
        Settings(), {"GATEWAY_TENANT_ID": "grant_42", "GATEWAY_ALLOTMENT_USD": "12.50"}
    )
    assert (config.tenant_id, config.allotment_usd) == ("grant_42", Decimal("12.50"))
    assert load_livepeer_settings(Settings(), {}).allotment_usd is None
    # A copied .env leaves both empty until the grant exists; the engine start then refuses.
    empty = load_livepeer_settings(
        Settings(), {"GATEWAY_TENANT_ID": "", "GATEWAY_ALLOTMENT_USD": ""}
    )
    assert (empty.tenant_id, empty.allotment_usd) == ("default", None)
    # The engine's earlier name for the tenant is not read as it.
    renamed = load_livepeer_settings(Settings(), {"GATEWAY_APPLICATION_ID": "grant_42"})
    assert renamed.tenant_id == "default"


class CountingManager(FakeAllocationManager):
    """Batteries, as Builder Core's fake plays it, with a grant for the tenant `default`."""

    def __init__(self):
        super().__init__()
        self.add_grant("default")

    @property
    def allotments(self):
        return [call for call in self.calls if call == "create_key_for_grant"]


async def test_the_gateway_actor_is_allotted_once_and_a_repeat_moves_no_money():
    manager = CountingManager()
    transport = ScriptedTransport(steps=[ScriptedTransport.ok()])
    supply = EngineSupply(allocation_manager=manager, grants_manager=manager, transport=transport)
    actor = ActorContext(actor_id=ALLOTTED.actor_id, permissions=frozenset({"jobs.run"}))
    request = JobRequest(app="chat", path="/v1/chat/completions")
    async with make_engine(runners=[runner("chat")], supply=supply) as engine:
        with pytest.raises(JobFailed) as unallotted:
            await engine.jobs.run(actor, request)
        assert unallotted.value.job.failure.kind == "not_provisioned"

        await allot_actor(engine, ALLOTTED)
        assert len(manager.allotments) == 1
        admin = ActorContext(actor_id="operator", credential_kind="clearinghouse_admin")
        held = await engine.payments.get_actor(admin, "default", ALLOTTED.actor_id)
        assert held.allocation_id and held.credential_custody == "secret_store"
        assert (await engine.jobs.run(actor, request)).job.state == "succeeded"

        # A restart repeats the command: the engine answers from its record, not the provider.
        await allot_actor(engine, ALLOTTED)
        # A changed amount finds the actor allotted and tops nothing up.
        await allot_actor(engine, ALLOTTED.model_copy(update={"allotment_usd": Decimal(9)}))
        assert len(manager.allotments) == 1
        again = await engine.payments.get_actor(admin, "default", ALLOTTED.actor_id)
        assert again.allocation_id == held.allocation_id


@pytest.mark.parametrize(
    "settings",
    [
        ALLOTTED.model_copy(update={"tenant_id": "private-grant"}),  # no such grant
        ALLOTTED.model_copy(update={"allotment_usd": Decimal(10**9)}),  # more than the grant holds
        ALLOTTED.model_copy(update={"actor_id": "private-actor-" + "x" * 200}),  # not storable
    ],
    ids=["unknown-grant", "over-the-grant", "long-actor"],
)
async def test_a_failed_allotment_names_settings_and_no_values(settings):
    async with make_engine() as engine:
        with pytest.raises(ValueError, match="GATEWAY_TENANT_ID") as exc:
            await allot_actor(engine, settings)
        assert "private" not in str(exc.value) and exc.value.__cause__ is None


async def test_allotment_needs_an_amount():
    async with make_engine() as engine:
        with pytest.raises(ValueError, match="GATEWAY_ALLOTMENT_USD"):
            await allot_actor(engine, LivepeerSettings())


@pytest.mark.parametrize("tenant", [None, "", "  "], ids=["unset", "empty", "blank"])
async def test_the_live_engine_refuses_an_unset_tenant_before_it_opens_anything(
    monkeypatch, tmp_path, tenant
):
    """A copied .env leaves GATEWAY_TENANT_ID empty until first-run.sh writes the grant's id. The
    fakes' tenant `default` would then reach a real grant manager, so the start is refused."""
    engine_env(monkeypatch, tmp_path)
    values = {"GATEWAY_ALLOTMENT_USD": "5"}
    if tenant is not None:
        values["GATEWAY_TENANT_ID"] = tenant
    options = load_livepeer_settings(Settings(), values)

    async def unexpected_create(*args, **kwargs):
        pytest.fail("an unset tenant must not open the engine")

    monkeypatch.setattr(BuilderEngine, "create", unexpected_create)
    with pytest.raises(ValueError, match="GATEWAY_TENANT_ID") as exc:
        await build_engine(options)
    assert "first-run.sh" in str(exc.value)

    # A named tenant starts, the fakes' own id included: naming it is the operator's choice.
    engine = FakeEngine(streaming=True)
    allotted_from = []

    async def create(settings, **kwargs):
        return engine

    async def allotted(built, settings):
        allotted_from.append(settings.tenant_id)

    monkeypatch.setattr(BuilderEngine, "create", create)
    monkeypatch.setattr("inference_gateway.runtime.allot_actor", allotted)
    for grant in ["grant_42", "default"]:
        named = load_livepeer_settings(Settings(), {**values, "GATEWAY_TENANT_ID": grant})
        assert await build_engine(named) is engine
    assert allotted_from == ["grant_42", "default"]


@pytest.mark.parametrize("tenant", ["default", "missing-grant"])
async def test_build_engine_allots_before_it_hands_the_engine_over(monkeypatch, tmp_path, tenant):
    engine_env(monkeypatch, tmp_path)
    stopped = []
    async with make_engine() as engine:

        async def create(settings, **kwargs):
            return engine

        async def stop():
            stopped.append(True)

        monkeypatch.setattr(BuilderEngine, "create", create)
        monkeypatch.setattr(engine, "stop", stop)
        settings = ALLOTTED.model_copy(update={"tenant_id": tenant})
        if tenant == "default":
            assert await build_engine(settings) is engine
            admin = ActorContext(actor_id="operator", credential_kind="clearinghouse_admin")
            assert (await engine.payments.get_actor(admin, tenant, settings.actor_id)).allocation_id
            assert not stopped
        else:
            with pytest.raises(ValueError, match="GATEWAY_TENANT_ID"):
                await build_engine(settings)
            assert stopped == [True]  # what the gateway opened, it closes
        monkeypatch.undo()


async def test_build_engine_accepts_the_work_role_and_allots_its_actor_once(monkeypatch, tmp_path):
    """The worker-role deployment: no Batteries setting, a clearinghouse instead, and the actor
    still allotted once at startup. The engine and its allocation manager are test doubles, so this
    does not show that the allotment goes through the clearinghouse."""
    engine_env(
        monkeypatch,
        tmp_path,
        LPB_ROLE="work",
        LPB_BATTERIES_URL=None,
        LPB_BATTERIES_TOKEN=None,
        LPB_CLEARINGHOUSE_URL="https://clearinghouse.test",
        LPB_CLEARINGHOUSE_TOKEN="private-secret",
        LPB_CLEARINGHOUSE_TENANT_ID="default",
    )
    manager = CountingManager()
    transport = ScriptedTransport(steps=[ScriptedTransport.ok()])
    supply = EngineSupply(allocation_manager=manager, grants_manager=manager, transport=transport)
    async with make_engine(supply=supply) as engine:

        async def create(settings, **kwargs):
            return engine

        monkeypatch.setattr(BuilderEngine, "create", create)
        assert await build_engine(ALLOTTED) is engine
        assert len(manager.allotments) == 1


async def test_discovery_filters_app_and_origin_without_owning_source():
    meta = runner_metadata("m", CHAT)

    class Source:
        async def fetch(self):
            return (
                runner("chat", orchestrator_url="https://orch.example", metadata=meta),
                runner("chat", orchestrator_url="https://orch.example:444", metadata=meta),
                runner("decision", orchestrator_url="https://orch.example", metadata=meta),
                runner("chat", orchestrator_url="https://other.example", metadata=meta),
            )

    source = FilteredDiscovery(Source(), frozenset({"chat"}), ("https://orch.example:443",))
    found = await source.fetch()
    assert len(found) == 1 and found[0].orchestrator_url == "https://orch.example"


@pytest.mark.parametrize("mode", ["validated", "native"])
async def test_discovery_configuration_is_required_before_engine_creation(
    monkeypatch, tmp_path, mode
):
    engine_env(monkeypatch, tmp_path, LPB_DISCOVERY_URL=None)
    options = LivepeerSettings(
        routes=(ModelRoute(name="m", app="chat", mode=mode),),
        tenant_id="default",
        allotment_usd=Decimal(5),
    )
    created = []
    engine = FakeEngine(streaming=True)

    async def create(settings, **kwargs):
        created.append(settings.discovery_url)
        return engine

    async def allotted(built, settings):
        assert built is engine and settings == options

    monkeypatch.setattr(BuilderEngine, "create", create)
    monkeypatch.setattr("inference_gateway.runtime.allot_actor", allotted)
    with pytest.raises(ValueError) as exc:
        await build_engine(options)
    assert "LPB_DISCOVERY_URL" in str(exc.value)
    assert "private-secret" not in str(exc.value)
    assert created == []
    monkeypatch.setenv("LPB_DISCOVERY_URL", "http://discovery.test:8939/discovery")
    assert await build_engine(options) is engine
    assert created == ["http://discovery.test:8939/discovery"]


@pytest.mark.parametrize("mode,per_actor", [("realtime", 20), ("native", 2)])
async def test_the_one_actor_may_hold_every_realtime_session(
    monkeypatch, tmp_path, mode, per_actor
):
    """Core allows an actor two sessions by default, and every customer's is this actor's."""
    engine_env(monkeypatch, tmp_path, LPB_MAX_SESSIONS="64")
    created = []

    async def create(settings, **kwargs):
        created.append((settings.max_sessions, settings.max_sessions_per_actor))
        return FakeEngine(streaming=True)

    async def allotted(built, settings):
        return None

    monkeypatch.setattr(BuilderEngine, "create", create)
    monkeypatch.setattr("inference_gateway.runtime.allot_actor", allotted)
    route = ModelRoute(name="m", app="chat", mode=mode)
    await build_engine(
        ALLOTTED.model_copy(update={"routes": (route,), "realtime_max_sessions": 20})
    )
    assert created == [(64, per_actor)]


@pytest.mark.parametrize("missing", ["raw_body", "content_type", "headers", "return_http_errors"])
async def test_native_contract_mismatch_fails_before_engine_creation(monkeypatch, missing):
    from inference_gateway.runtime import BuilderEngine, JobRequest

    fields = dict(JobRequest.model_fields)
    fields.pop(missing)
    monkeypatch.setattr(JobRequest, "__pydantic_fields__", fields)

    async def unexpected_create(*args, **kwargs):
        pytest.fail("Incompatible native engine must not open resources")

    monkeypatch.setattr(BuilderEngine, "create", unexpected_create)
    settings = LivepeerSettings(routes=(ModelRoute(name="m", app="chat", mode="native"),))
    with pytest.raises(ValueError, match="lacks the native HTTP contract"):
        await build_engine(settings)


async def test_native_requires_response_headers_before_engine_creation(monkeypatch):
    import inference_gateway.runtime as runtime

    monkeypatch.setattr(runtime, "JobStreamApi", object)
    settings = LivepeerSettings(routes=(ModelRoute(name="m", app="chat", mode="native"),))
    with pytest.raises(ValueError, match="uv sync --locked"):
        await build_engine(settings)


OPT_OUT = "GATEWAY_ALLOW_UNAUTHENTICATED"


@pytest.mark.parametrize(
    "extra",
    [{}, {"GATEWAY_ACCOUNTING_DB": ""}, {OPT_OUT: ""}, {OPT_OUT: "false"}],
)
def test_the_paid_backend_refuses_to_start_without_authentication(extra):
    with pytest.raises(ValueError) as refused:
        load_settings({"GATEWAY_BACKEND": "livepeer", **extra})
    for name in ("GATEWAY_ACCOUNTING_DB", "GATEWAY_API_KEY", OPT_OUT):
        assert name in str(refused.value)


@pytest.mark.parametrize(
    "env",
    [
        {"GATEWAY_BACKEND": "livepeer", "GATEWAY_ACCOUNTING_DB": "/data/gateway.db"},
        {"GATEWAY_BACKEND": "livepeer", "GATEWAY_API_KEY": "key"},
        {"GATEWAY_BACKEND": "livepeer", OPT_OUT: "true"},
        {"GATEWAY_BACKEND": "fake"},
        {},
    ],
)
def test_authenticated_opted_out_and_fake_gateways_start(env):
    assert load_settings(env).backend == env.get("GATEWAY_BACKEND", "fake")


def test_the_authentication_opt_out_takes_only_true_or_false():
    with pytest.raises(ValueError, match=OPT_OUT) as refused:
        load_settings({"GATEWAY_BACKEND": "livepeer", OPT_OUT: "private-typo"})
    assert "private-typo" not in str(refused.value)


async def test_an_engine_limit_below_a_realtime_route_stops_the_start(monkeypatch, tmp_path):
    """Otherwise every session fails later, as if its runners were busy."""
    created = []

    async def create(settings, **kwargs):
        created.append(settings.session_max_duration_s)
        return FakeEngine(streaming=True)

    async def allotted(built, settings):
        return None

    monkeypatch.setattr(BuilderEngine, "create", create)
    monkeypatch.setattr("inference_gateway.runtime.allot_actor", allotted)
    route = ModelRoute(name="m", app="chat", mode="realtime")
    options = ALLOTTED.model_copy(update={"routes": (route,)})
    engine_env(monkeypatch, tmp_path, LPB_SESSION_MAX_DURATION_S="3629")
    with pytest.raises(ValueError, match="LPB_SESSION_MAX_DURATION_S must be at least 3630"):
        await build_engine(options)
    assert created == []
    engine_env(monkeypatch, tmp_path, LPB_SESSION_MAX_DURATION_S="3630")
    await build_engine(options)
    assert created == [3630]


def test_the_longest_realtime_session_fits_the_engines_day():
    assert RealtimeOptions(max_session_seconds=86370).max_session_seconds == 86370
    with pytest.raises(ValueError, match="86370"):
        RealtimeOptions(max_session_seconds=86371)
