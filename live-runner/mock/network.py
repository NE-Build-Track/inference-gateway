"""A gateway selling the mock runner's models, with nothing paid on the network.

Real: the gateway, its ledger and prices, Builder Core's engine, its HTTP calls and its reading of
discovery. With `node=True` the calls also pass through livepeer/node's orchestrator and its
discovery service, in Docker. Not real: the models, and payment, because the node runs offchain.
"""

import asyncio
import json
import os
import socket
import subprocess
from collections.abc import AsyncIterator, Iterator
from contextlib import AsyncExitStack, asynccontextmanager, contextmanager
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import count
from pathlib import Path
from typing import Any
from uuid import uuid4

import anthropic
import httpx2
import openai
import typesafe_sdk
import uvicorn
from livepeer_builder import EngineSupply
from livepeer_builder.adapters.clock import SystemClock
from livepeer_builder.adapters.sdk import HttpDiscoverySource, SdkRunnerTransport
from livepeer_builder.testing import make_engine
from runner import MODELS, mock_runner
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.adapters.runner_metadata import PROFILES
from inference_gateway.app import create_app
from inference_gateway.config import LivepeerSettings, ModelRoute, Settings
from inference_gateway.core.accounting import Price
from inference_gateway.runtime import admission, allot_actor

# Compose pins the same release. It holds the orchestrator and the discovery service.
NODE_IMAGE = os.environ.get(
    "MOCK_NODE_IMAGE",
    "livepeer/node:v1.0.13@sha256:f89b233d7ce5a8d392412e0d9b01e42ecce598f2d2954ed25cb190fe55a84a34",
)
CREDIT = Decimal(100)
IMAGE_PRICE = Decimal("0.03")
MINUTE_PRICE = Decimal("0.60")  # A cent for each second.
MILLIONTH = Decimal("0.000001")  # What an input token or a character costs. An output token is two.
# The one that holds a session. A node tells it apart by its mode, and nobody reads its metadata.
VOICE, VOICE_APP = "mock-voice", "mock/voice"
PRICES = [
    *(Price.by_image(f"{m}-1", m, "usd", IMAGE_PRICE) for m in ("mock-image", "mock-flux")),
    *(
        Price(f"{m}-1", m, "usd", Decimal(1), Decimal(2))
        for m in ("mock-chat", "mock-text", "mock-embedding", "mock-decision", "mock-systemone")
    ),
    *(
        Price.by_character(f"{m}-1", m, "usd", Decimal(1))
        for m in ("mock-moderation", "mock-speech")
    ),
    *(Price.by_minute(f"{m}-1", m, "usd", MINUTE_PRICE) for m in ("mock-whisper", VOICE)),
]


def metadata(model: str, endpoints: tuple[str, ...]) -> str:
    value = {
        "inference_contract": 1,
        "model_name": model,
        "runtime": {"name": "proxy", "image": "mock/runner@sha256:" + "0" * 64},
        "deployment_revision": "sha256:" + "0" * 64,
        "endpoints": {name: PROFILES[name] for name in endpoints},
        "limits": {"context_tokens": 4096},
        "admission": "candidate",
    }
    return json.dumps(value, separators=(",", ":"))


@dataclass
class Network:
    base: str
    key: str
    user: str
    ledger: SQLiteLedger
    calls: list[str]  # The paths of the requests the runner received.

    def client(self, *, strict: bool = True, **options: Any) -> openai.AsyncOpenAI:
        """OpenAI's client, which here refuses an answer that doesn't match its own types. Two real
        answers don't: a vector in base64, and a null `finish_reason` in a streamed completion."""
        settings = {"api_key": self.key, "max_retries": 0, "timeout": 60, **options}
        return openai.AsyncOpenAI(
            base_url=self.base + "/v1", _strict_response_validation=strict, **settings
        )

    def anthropic(self, **options: Any) -> anthropic.AsyncAnthropic:
        return anthropic.AsyncAnthropic(
            base_url=self.base,
            api_key=self.key,
            max_retries=0,
            timeout=60,
            _strict_response_validation=True,
            **options,
        )

    def typesafe(self, model: str) -> typesafe_sdk.AsyncTypeSafeClient:
        return typesafe_sdk.AsyncTypeSafeClient(
            base_url=self.base,
            api_key=self.key,
            model=model,
            retry=typesafe_sdk.RetryPolicy(max_retries=0),
            compression=False,
        )

    def http(self) -> httpx2.AsyncClient:
        headers = {"Authorization": f"Bearer {self.key}"}
        return httpx2.AsyncClient(base_url=self.base, headers=headers, timeout=60)

    def customer(self, credit: str) -> str:
        """Another customer's key."""
        user = self.ledger.create_user("Another")
        if Decimal(credit):
            self.ledger.credit(user, Decimal(credit), "opening", uuid4().hex)
        return self.ledger.create_key(user, "k", frozenset({"inference"}))[1]

    @property
    def rows(self) -> list[dict[str, Any]]:
        """The first customer's requests, oldest first."""
        found = self.ledger.rows(self.ledger.authenticate(self.key), 0, 253402300799.0)
        return sorted(found, key=lambda row: row["created"])

    @property
    def money(self) -> tuple[Decimal, Decimal]:
        """What the first customer has spent, and what is held."""
        found = self.ledger.balance(self.user)
        return CREDIT - Decimal(found["balance"]), Decimal(found["held"])


class Server(uvicorn.Server):
    """Leaves Ctrl+C to the program, which stops its servers in order."""

    @contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


@asynccontextmanager
async def served(app: Any, port: int = 0) -> AsyncIterator[str]:
    """The app on a loopback port, or on any that is free."""
    listener = socket.create_server(("127.0.0.1", port))
    server = Server(uvicorn.Config(app, log_level="error", lifespan="on"))
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        while not server.started:
            if task.done():
                await task
                raise RuntimeError("The server didn't start")
            await asyncio.sleep(0.01)
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        server.should_exit = True
        await task
        listener.close()


def inventory() -> Starlette:
    """The discovery document a node would serve for the mock's models."""

    async def discovery(request: Any) -> JSONResponse:
        runner = request.app.state.runner
        runners = [
            {
                "observed_at": "2026-12-23T00:00:00Z",
                "url": f"{runner}/apps/{model}/app",
                "app": app,
                "metadata": metadata(model, endpoints),
                "mode": "single-shot",
                "capacity": 8,
                "capacity_used": 0,
                "capacity_available": 8,
                "price_info": {"price": 0, "currency": "wei", "unit": "seconds"},
            }
            for model, (app, endpoints) in MODELS.items()
        ]
        voice = {"app": VOICE_APP, "mode": "persistent", "metadata": ""}
        runners.append({**runners[0], **voice, "url": f"{runner}/apps/{VOICE}/session"})
        return JSONResponse([{"address": runner, "runners": runners}])

    return Starlette(routes=[Route("/discovery", discovery)])


# Eight for each process, below those that the system gives out by itself. Otherwise somebody else
# could take one before the container that it is meant for has started.
PORTS = count(20_000 + os.getpid() % 1500 * 8)


def is_free(port: int) -> bool:
    try:
        socket.create_server(("127.0.0.1", port)).close()
    except OSError:
        return False
    return True


def free_port() -> int:
    return next(filter(is_free, PORTS))


async def docker(*command: str) -> None:
    done = await asyncio.to_thread(
        subprocess.run, ["docker", *command], capture_output=True, text=True
    )
    if done.returncode:
        raise RuntimeError(f"docker {command[0]}: {done.stderr.strip()}")


@asynccontextmanager
async def container(name: str, image: str, program: str, config: Path) -> AsyncIterator[None]:
    """Runs on the host's own network, listening on loopback only, and leaves nothing behind."""
    try:
        await docker(
            *("run", "-d", "--name", name, "--network", "host", "--tmpfs", "/data"),
            *("--user", "0:0", "-v", f"{config}:/etc/mock:ro", "--entrypoint", program),
            *(image, "--config", f"/etc/mock/{config.name}.toml"),
        )
        yield
    finally:
        await asyncio.to_thread(subprocess.run, ["docker", "rm", "-f", name], capture_output=True)


@asynccontextmanager
async def real_node(runner: str, directory: Path) -> AsyncIterator[str]:
    """The mock behind livepeer/node: an offchain orchestrator, and its discovery service."""
    node, found, name = free_port(), free_port(), "mock-" + uuid4().hex[:8]
    grant = json.dumps([runner.removeprefix("http://")])
    settings = {
        "node": [
            'DataDir = "/data"',
            f'Listen = "127.0.0.1:{node}"',
            f'MetricsListen = "127.0.0.1:{free_port()}"',
            f'ServiceURL = "http://127.0.0.1:{node}"',
            'RunnerConfig = "/etc/mock/runners.toml"',
            f"RunnerGrants = {grant}",
            f"HealthGrants = {grant}",
        ],
        "discovery": [
            f'Listen = "127.0.0.1:{found}"',
            f'MetricsListen = "127.0.0.1:{free_port()}"',
            f'Nodes = ["http://127.0.0.1:{node}"]',
            f'Grants = ["127.0.0.1:{node}"]',
            'RefreshInterval = "1s"',
        ],
    }
    for part, lines in settings.items():
        (directory / part).mkdir()
        (directory / part / f"{part}.toml").write_text("\n".join(lines) + "\n")
    listed = [(m, app, "single-shot", metadata(m, names)) for m, (app, names) in MODELS.items()]
    listed.append((VOICE, VOICE_APP, "persistent", ""))
    (directory / "node/runners.toml").write_text(
        "\n".join(
            f"[[Runners]]\nID = {json.dumps(model)}\nRunnerURL = {json.dumps(runner)}\n"
            f"App = {json.dumps(app)}\nMetadata = {json.dumps(about)}\n"
            f'Mode = "{mode}"\nStatus = "ready"\nCapacity = 8\n'
            f'HealthURL = "{runner}/health"\nHealthCode = 200\n'
            '[Runners.PriceInfo]\nPrice = 0.0\nCurrency = "usd"\nUnit = "hour"\n'
            for model, app, mode, about in listed
        )
    )
    async with (
        container(name + "-node", NODE_IMAGE, "livepeer-orchestrator", directory / "node"),
        container(name + "-discovery", NODE_IMAGE, "livepeer-discovery", directory / "discovery"),
        httpx2.AsyncClient() as client,
    ):
        url = f"http://127.0.0.1:{found}/discovery"
        for _ in range(100):
            try:
                entries = (await client.get(url)).json()
                ready = sum(
                    r.get("capacity_available", 0) > 0
                    for entry in entries
                    for r in entry.get("runners") or []
                )
                if ready == len(listed):
                    yield url
                    return
            except (httpx2.HTTPError, ValueError):
                pass
            await asyncio.sleep(0.2)
        said = ""
        for part in settings:
            command = ["docker", "logs", "--tail", "8", f"{name}-{part}"]
            logs = await asyncio.to_thread(subprocess.run, command, capture_output=True, text=True)
            said += f"\n{part}:\n{logs.stdout}{logs.stderr}"
        raise RuntimeError("The node didn't list the mock runner" + said)


@dataclass
class Supplied:
    """What a gateway needs to buy from the mock runner: `create_app(**supplied.gateway)`."""

    options: LivepeerSettings
    engine: Any
    calls: list[str]

    @property
    def gateway(self) -> dict[str, Any]:
        async def factory(_: LivepeerSettings) -> Any:
            return self.engine

        return {"livepeer_settings": self.options, "engine_factory": factory}


@asynccontextmanager
async def supplied(
    directory: Path, *, node: bool = False, pace: float = 0
) -> AsyncIterator[Supplied]:
    """The mock runner, whoever lists it, and an engine that finds it there."""
    runner = mock_runner(pace)
    async with AsyncExitStack() as stack:
        runner_url = await stack.enter_async_context(served(runner))
        if node:
            discovery = await stack.enter_async_context(real_node(runner_url, directory))
        else:
            listing = inventory()
            listing.state.runner = runner_url
            discovery = await stack.enter_async_context(served(listing)) + "/discovery"
        options = LivepeerSettings(
            routes=(
                *(ModelRoute(name=m, app=app) for m, (app, _) in MODELS.items()),
                ModelRoute(name=VOICE, app=VOICE_APP, mode="realtime"),
            ),
            allotment_usd=Decimal(5),
        )

        def reading_discovery(parts: Any) -> Any:
            source = HttpDiscoverySource(discovery)
            return admission(options)(replace(parts, discovery_source=source))

        engine = await stack.enter_async_context(
            make_engine(
                supply=EngineSupply(clock=SystemClock(), transport=SdkRunnerTransport(None)),
                decorate=reading_discovery,
                database_url=f"sqlite+aiosqlite:///{directory / 'engine.db'}",
            )
        )
        await allot_actor(engine, options)
        yield Supplied(options, engine, runner.state.calls)


@asynccontextmanager
async def network(directory: Path, *, node: bool = False) -> AsyncIterator[Network]:
    async with supplied(directory, node=node) as supply:
        ledger = SQLiteLedger(str(directory / "gateway.db"))
        user = ledger.create_user("Customer")
        ledger.credit(user, CREDIT, "opening", "opening")
        key = ledger.create_key(user, "k", frozenset({"inference", "reports"}))[1]
        for price in PRICES:
            ledger.set_price(price)
        settings = Settings(backend="livepeer", accounting_db=ledger.path)
        async with served(create_app(settings=settings, **supply.gateway)) as base:
            yield Network(base, key, user, ledger, supply.calls)
