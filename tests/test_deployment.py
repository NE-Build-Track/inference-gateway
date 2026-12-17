"""Validate generated deployment contracts without a GPU or paid network calls."""

import re
import subprocess
import sys
import tomllib
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("mode", ["offchain", "onchain"])
def test_orchestrator_config_rendering(tmp_path, mode):
    env = tmp_path / ".env"
    env.write_text(
        "ORCHESTRATOR_SERVICE_URL=https://inference.example\n"
        "ORCHESTRATOR_ADDRESS=0x" + "1" * 40 + "\nRUNNER_PRICE_USD=1.25\n"
    )
    output = tmp_path / "generated"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "deploy/livepeer/orchestrator/render-config.py"),
            "--env-file",
            str(env),
            "--output",
            str(output),
            "--mode",
            mode,
        ],
        check=True,
    )
    config = tomllib.loads((output / "orchestrator.toml").read_text())
    runners = tomllib.loads((output / "runners.toml").read_text())
    assert config["ServiceURL"] == "https://inference.example"
    assert config["RunnerConfig"] == "/etc/livepeer/runners.toml"
    assert runners["Runners"][0]["RunnerURL"] == "http://vllm:8000"
    # A TOML number: the node reads Price as a json.Number.
    assert runners["Runners"][0]["PriceInfo"]["Price"] == 1.25
    assert ("Network" in config) == (mode == "onchain")


@pytest.mark.parametrize(
    "extra,expected",
    [("", "gateway-model"), ("SERVED_MODEL_NAME=team/model:v1\n", "team/model:v1")],
)
def test_rendered_runner_declares_the_model_the_gateway_routes_by(tmp_path, extra, expected):
    from livepeer_runner_contract import Envelope, Registry, deployment_revision, parse_envelope
    from livepeer_runner_contract.check import check_registrations, read_registrations

    env = tmp_path / ".env"
    env.write_text(extra)
    output = tmp_path / "generated"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "deploy/livepeer/orchestrator/render-config.py"),
            "--env-file",
            str(env),
            "--output",
            str(output),
            "--mode",
            "offchain",
        ],
        check=True,
    )
    text = (output / "runners.toml").read_text()
    rendered = tomllib.loads(text)["Runners"][0]
    # Runner contract v1: the App ID is a capability, and the envelope names the model.
    assert rendered["App"] == "chat"
    envelope = parse_envelope(rendered["Metadata"])
    assert isinstance(envelope, Envelope) and envelope.model.name == expected
    assert envelope.endpoints["chat_completions"].profile == "openai.chat.v2"
    # The renderer's own copy of the recipe agrees with the standard's library.
    assert envelope.deployment_revision == deployment_revision(
        [
            "vllm/vllm-openai@sha256:" + envelope.runtime.image.removeprefix("sha256:"),
            "python@sha256:6dd8b6dab6b3adc7812bab69eca5dbdc1a5cc690ad28306d234ffb4ef8ac9753",
        ],
        ["openai.chat.v2"],
        {"runtime": "vllm", "tool_parser": "hermes"},
        envelope.model,
    )
    registry = Registry.load()
    registrations = read_registrations(text, name="runners.toml")
    assert (
        check_registrations(registrations, registry=registry, capabilities=registry.capabilities)
        == []
    )
    # The readiness service installs the standard's tool, pinned as the bundle pins it, and
    # self-tests the registration it reads from the rendered block.
    requirements = ROOT / "live-runner/tooling/readiness.txt"
    assert (output / "readiness.txt").read_bytes() == requirements.read_bytes()
    compose = (ROOT / "deploy/livepeer/orchestrator/compose.yaml").read_text()
    assert "./config/generated/runners.toml:/app/runners.toml:ro" in compose
    assert (
        "exec python -m livepeer_runner_contract ready --block /app/runners.toml\n"
        "        --engine-health http://vllm:8000/health --listen 0.0.0.0:8080"
    ) in compose


def render_onchain(tmp_path, extra=""):
    env = tmp_path / ".env"
    env.write_text("ORCHESTRATOR_ADDRESS=0x" + "1" * 40 + "\n" + extra)
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "deploy/livepeer/orchestrator/render-config.py"),
            "--env-file",
            str(env),
            "--output",
            str(tmp_path / "generated"),
            "--mode",
            "onchain",
        ],
        capture_output=True,
        text=True,
    )


def test_default_tickets_are_worth_more_than_capped_redemption_gas(tmp_path):
    assert render_onchain(tmp_path).returncode == 0
    config = tomllib.loads((tmp_path / "generated/orchestrator.toml").read_text())
    face, fee_cap = int(config["TicketFaceValue"]), int(config["RedeemerMaxFeePerGas"])
    assert face == 400_000_000_000_000
    assert face >= fee_cap * 250_000
    # 2e10 wei per ticket, a one-in-20,000 chance: a $0.001 request needs about 22 tickets,
    # so whole-ticket rounding overpays by at most one small ticket.
    assert int(config["TicketWinProb"]) == (2**256 - 1) * 20_000_000_000 // face


def test_gateway_signer_bounds_tickets_and_accepts_default_terms(tmp_path):
    signer = tomllib.loads((ROOT / "deploy/livepeer/gateway/config/signer.toml").read_text())
    assert render_onchain(tmp_path).returncode == 0
    config = tomllib.loads((tmp_path / "generated/orchestrator.toml").read_text())
    ev = int(config["TicketWinProb"]) * int(config["TicketFaceValue"]) // (2**256 - 1)
    # Third-party orchestrators set their own ticket terms and keep fixed-price surplus.
    assert ev <= int(signer["MaxTicketEV"]) <= 100_000_000_000
    assert Decimal(signer["MaxFixedPrice"]) <= Decimal("0.01")


@pytest.mark.parametrize(
    "extra",
    [
        "TICKET_FACE_VALUE_WEI=400000000000\n",  # the upstream example: below gas
        "REDEEMER_MAX_FEE_PER_GAS_WEI=2000000000\n",  # ceiling raises worst-case gas above face
        "TICKET_EV_WEI=400000000000000\n",  # a certain win is not a lottery ticket
        "TICKET_EV_WEI=0\n",
    ],
)
def test_uneconomic_ticket_parameters_are_rejected(tmp_path, extra):
    result = render_onchain(tmp_path, extra)
    assert result.returncode != 0
    assert not (tmp_path / "generated/orchestrator.toml").exists()


def test_paid_config_requires_explicit_identity(tmp_path):
    env = tmp_path / ".env"
    env.write_text("ORCHESTRATOR_ADDRESS=\n")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "deploy/livepeer/orchestrator/render-config.py"),
            "--env-file",
            str(env),
            "--output",
            str(tmp_path / "generated"),
            "--mode",
            "onchain",
        ],
        capture_output=True,
    )
    assert result.returncode != 0
    assert not (tmp_path / "generated/orchestrator.toml").exists()


GATEWAY = ROOT / "deploy/livepeer/gateway"


def test_shutdown_is_bounded_and_compose_waits_for_it(monkeypatch):
    """Docker kills after `stop_grace_period`; uvicorn and then the engine must fit inside it."""
    from livepeer_builder import EngineSettings

    from inference_gateway import __main__ as entry

    started = {}
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **options: started.update(options))
    monkeypatch.setattr(sys, "argv", ["gateway"])
    entry.main()
    graceful = started["timeout_graceful_shutdown"]
    assert graceful == entry.GRACEFUL_SHUTDOWN_SECONDS > 0
    engine = EngineSettings()
    needed = graceful + engine.stream_drain_timeout_s + 2 * engine.stream_finalize_timeout_s
    [grace] = re.findall(
        r"^    stop_grace_period: (\d+)s$", (GATEWAY / "compose.yaml").read_text(), re.M
    )
    assert int(grace) >= needed + 5  # and the ledger's last write, which waits 5 s for a lock


ENV_EXAMPLES = sorted(ROOT.glob("deploy/**/.env.example"))


@pytest.mark.parametrize("path", ENV_EXAMPLES, ids=lambda p: p.parent.name)
def test_env_examples_keep_comments_off_value_lines(path):
    """Compose reads `NAME=   # note` as the value `# note`, so an unset value looks set."""
    for line in path.read_text().splitlines():
        if line and not line.startswith("#"):
            name, value = line.split("=", 1)
            assert name.isidentifier() and "#" not in value and value == value.strip(), line


def test_every_env_example_is_checked():
    assert {p.parent.name for p in ENV_EXAMPLES} == {"gateway", "orchestrator"}


def interpolated(name, env):
    """The container's value of one variable, by Compose's rules for `${X-y}` and `${X:-y}`."""
    text = (GATEWAY / "compose.yaml").read_text()
    [(operator, default)] = re.findall(rf"^      {name}: \$\{{{name}(:?-)([^}}]*)\}}$", text, re.M)
    value = env.get(name)
    return default if value is None or (operator == ":-" and not value) else value


@pytest.mark.parametrize(
    "name,default",
    [
        ("GATEWAY_ACCOUNTING_DB", "/data/gateway.db"),
        ("LPB_DISCOVERY_URL", "http://discovery:8939/discovery"),
    ],
)
def test_compose_defaults_can_be_turned_off_with_an_empty_value(name, default):
    assert interpolated(name, {}) == default
    assert interpolated(name, {name: "other"}) == "other"
    assert interpolated(name, {name: ""}) == ""


def test_shared_key_and_clearinghouse_discovery_work_from_compose_values():
    from livepeer_builder import EngineSettings

    from inference_gateway.runtime import load_settings

    env = {
        "GATEWAY_BACKEND": "livepeer",
        "GATEWAY_API_KEY": "key",
        "GATEWAY_ACCOUNTING_DB": interpolated(
            "GATEWAY_ACCOUNTING_DB", {"GATEWAY_ACCOUNTING_DB": ""}
        ),
    }
    assert load_settings(env).accounting_db is None
    settings = EngineSettings.from_env(
        {
            "LPB_ROLE": "work",
            "LPB_CLEARINGHOUSE_URL": "https://clearinghouse.test",
            "LPB_CLEARINGHOUSE_TOKEN": "token",
            "LPB_CLEARINGHOUSE_TENANT_ID": "grant",
            "LPB_BATTERIES_URL": "",
            "LPB_BATTERIES_TOKEN": "",
            "LPB_DISCOVERY_URL": interpolated("LPB_DISCOVERY_URL", {"LPB_DISCOVERY_URL": ""}),
        }
    )
    assert settings.discovery_url == "https://clearinghouse.test/v1/clearinghouse/discovery"


def test_the_railway_image_requires_issued_keys_by_default():
    text = (ROOT / "deploy/railway/gateway/Dockerfile").read_text()
    assert "GATEWAY_ACCOUNTING_DB=/data/gateway.db" in text
