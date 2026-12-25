"""Validate generated deployment contracts without a GPU or paid network calls."""

import ipaddress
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
    # The node resolves vllm and checks its address; a grant naming the hostname stops it starting.
    assert config["RunnerGrants"] == config["HealthGrants"] == ["172.16.235.10:8000"]
    # A TOML number: the node reads Price as a json.Number.
    assert runners["Runners"][0]["PriceInfo"]["Price"] == 1.25
    assert ("Network" in config) == (mode == "onchain")


ORCHESTRATOR = ROOT / "deploy/livepeer/orchestrator"


def render_offchain(tmp_path, env_text):
    env = tmp_path / ".env"
    env.write_text(env_text)
    return subprocess.run(
        [
            sys.executable,
            str(ORCHESTRATOR / "render-config.py"),
            "--env-file",
            str(env),
            "--output",
            str(tmp_path / "generated"),
        ],
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("source", ["defaults", "example"])
def test_grants_name_the_address_compose_gives_vllm(tmp_path, source):
    """Node v1.0.13 grants a private runner by IP only, so Compose and the renderer must agree."""
    compose = (ORCHESTRATOR / "compose.yaml").read_text()
    [address] = re.findall(r"^ +ipv4_address: \$\{RUNNER_ADDRESS:-([^}]+)\}$", compose, re.M)
    [subnet] = re.findall(r"^ +- subnet: \$\{RUNNER_SUBNET:-([^}]+)\}$", compose, re.M)
    example = (ORCHESTRATOR / ".env.example").read_text()
    assert f"\nRUNNER_ADDRESS={address}\n" in example and f"\nRUNNER_SUBNET={subnet}\n" in example
    assert ipaddress.IPv4Address(address) in ipaddress.IPv4Network(subnet)
    result = render_offchain(tmp_path, example if source == "example" else "")
    assert result.returncode == 0, result.stderr
    config = tomllib.loads((tmp_path / "generated/orchestrator.toml").read_text())
    assert config["RunnerGrants"] == config["HealthGrants"] == [f"{address}:8000"]


def test_grants_follow_a_configured_address(tmp_path):
    result = render_offchain(tmp_path, "RUNNER_SUBNET=10.20.0.0/16\nRUNNER_ADDRESS=10.20.3.4\n")
    assert result.returncode == 0, result.stderr
    config = tomllib.loads((tmp_path / "generated/orchestrator.toml").read_text())
    assert config["RunnerGrants"] == config["HealthGrants"] == ["10.20.3.4:8000"]


@pytest.mark.parametrize(
    "extra",
    [
        "RUNNER_ADDRESS=vllm\n",  # the node refuses a hostname grant
        "RUNNER_ADDRESS=172.16.236.10\n",  # outside the default subnet
        "RUNNER_ADDRESS=172.16.235.1\n",  # Docker's gateway
        "RUNNER_ADDRESS=172.16.235.0\n",
        "RUNNER_ADDRESS=172.16.235.255\n",
        "RUNNER_SUBNET=172.16.235.1/24\n",  # host bits set
        "RUNNER_SUBNET=fd00::/64\nRUNNER_ADDRESS=fd00::10\n",
    ],
)
def test_unusable_runner_addresses_are_rejected(tmp_path, extra):
    result = render_offchain(tmp_path, extra)
    assert result.returncode != 0
    assert "RUNNER_" in result.stderr
    assert not (tmp_path / "generated/orchestrator.toml").exists()


@pytest.mark.parametrize(
    "extra,expected",
    [("", "gateway-model"), ("SERVED_MODEL_NAME=team/model:v1\n", "team/model:v1")],
)
def test_rendered_runner_declares_the_model_the_gateway_routes_by(tmp_path, extra, expected):
    from livepeer_builder.testing import runner

    from inference_gateway.backends.discovery import model_name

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
    rendered = tomllib.loads((output / "runners.toml").read_text())["Runners"][0]
    # Model routing excludes a runner without this; the gateway reads it through discovery.
    assert model_name(runner("app", metadata=rendered["Metadata"])) == expected
    assert rendered["App"] == "inference/chat/default"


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
    """Docker kills after `stop_grace_period`; both ports and then the engine must fit inside it."""
    from livepeer_builder import EngineSettings

    from inference_gateway import __main__ as entry
    from inference_gateway.adapters.ledger import BUSY_SECONDS
    from inference_gateway.listener import CLOSE_SECONDS

    started = {}
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **options: started.update(options))
    monkeypatch.setattr(sys, "argv", ["gateway"])
    entry.main()
    graceful = started["timeout_graceful_shutdown"]
    assert graceful == entry.GRACEFUL_SHUTDOWN_SECONDS > 0
    engine = EngineSettings()
    needed = graceful + engine.stream_drain_timeout_s + 2 * engine.stream_finalize_timeout_s
    needed += engine.session_drain_timeout_s + CLOSE_SECONDS
    [grace] = re.findall(
        r"^    stop_grace_period: (\d+)s$", (GATEWAY / "compose.yaml").read_text(), re.M
    )
    # Then the ledger. At worst a locked one is waited for by the write that runs, by the next one,
    # and by the last try for what was set aside.
    assert int(grace) >= needed + 3 * BUSY_SECONDS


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


def test_on_chain_discovery_is_off_until_its_two_lines_are_uncommented():
    compose = (GATEWAY / "compose.yaml").read_text()
    [service] = re.findall(r"(?ms)^  onchain-discovery:\n(.*?)^  gateway:", compose)
    assert "profiles: [onchain]" in service and "network_mode" not in service
    [port] = re.findall(r'--listen, "0\.0\.0\.0:(\d+)"', service)
    text = (GATEWAY / "config/discovery.toml").read_text()
    shipped = tomllib.loads(text)
    assert shipped["Nodes"] and "Grants" not in shipped
    assert all(url.startswith("https://") for url in shipped["Nodes"])
    enabled = tomllib.loads(re.sub(r'(?m)^( *)# (?="http|Grants = )', r"\1", text))
    assert enabled["Nodes"] == [f"http://onchain-discovery:{port}", *shipped["Nodes"]]
    assert all(ipaddress.ip_network(grant).is_private for grant in enabled["Grants"])


def test_the_railway_image_requires_issued_keys_by_default():
    text = (ROOT / "deploy/railway/gateway/Dockerfile").read_text()
    assert "GATEWAY_ACCOUNTING_DB=/data/gateway.db" in text


def test_only_named_files_enter_a_gateway_image():
    """A secret or a new file in the checkout stays out of the build unless it is listed here."""
    rules = (ROOT / ".dockerignore").read_text().splitlines()
    rules = [rule for rule in rules if rule and not rule.startswith("#")]
    allowed = {rule[1:] for rule in rules if rule.startswith("!")}
    assert rules[0] == "*"
    assert allowed == {"pyproject.toml", "uv.lock", ".python-version", "LICENSE", "src"}
    for path in ("deploy/livepeer/gateway/Dockerfile", "deploy/railway/gateway/Dockerfile"):
        lines = (ROOT / path).read_text().splitlines()
        copies = [line.split()[1:-1] for line in lines if line.startswith("COPY ")]
        sources = {name for names in copies for name in names if not names[0].startswith("--")}
        assert sources == allowed


def service(name):
    """The lines of one service in the gateway's Compose file."""
    text = (GATEWAY / "compose.yaml").read_text()
    [block] = re.findall(rf"^  {name}:\n((?:(?:    .*)?\n)+)", text, re.M)
    return block


def test_the_internet_facing_portal_holds_and_reaches_only_what_it_needs():
    staff, customer = service("portal-staff"), service("portal-customer")
    assert "PORTAL_GATEWAY_KEY: ${PORTAL_CUSTOMER_GATEWAY_KEY:-}" in customer
    assert "PORTAL_GATEWAY_KEY: ${PORTAL_STAFF_GATEWAY_KEY:-}" in staff
    # The part they share is written once, in the staff service.
    shared = staff.split("      PORTAL_KIND: staff")[0]
    assert "_GATEWAY_KEY" not in shared and "STAFF" not in customer + shared
    # All of .env would bring the engine's secrets, and the usual network the services that pay.
    assert "env_file" not in staff + customer
    assert re.findall(r"networks: .*", staff + customer) == ["networks: [portal]"]
    assert "networks: [default, portal]" in service("gateway")
    ports = re.findall(r"ports: (.*)", staff + customer)
    assert len(ports) == 2 and all(port.startswith('["127.0.0.1:') for port in ports)
    for name in ("RESEND_API_KEY", "PORTAL_STAFF_GATEWAY_KEY", "PORTAL_CUSTOMER_GATEWAY_KEY"):
        assert f'      {name}: ""\n' in service("gateway")


def test_every_portal_setting_in_compose_is_in_the_example():
    used = set(re.findall(r"\$\{((?:PORTAL|RESEND)_\w+)", (GATEWAY / "compose.yaml").read_text()))
    example = (GATEWAY / ".env.example").read_text()
    assert used == set(re.findall(r"^# ((?:PORTAL|RESEND)_\w+)=", example, re.M))
