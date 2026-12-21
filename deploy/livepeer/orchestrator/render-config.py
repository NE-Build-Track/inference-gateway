"""Render explicit offchain/onchain node configuration; never fund or start services."""

import argparse
import ipaddress
import json
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

# Gas allowance for one winning-ticket redemption; a measured Arbitrum redemption used 191,870.
REDEMPTION_GAS = 250_000


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["offchain", "onchain"], default="offchain")
    parser.add_argument("--env-file", type=Path, default=Path(__file__).with_name(".env"))
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "config/generated")
    args = parser.parse_args()
    values = {}
    for line in args.env_file.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    values.update(os.environ)
    url = values.get("ORCHESTRATOR_SERVICE_URL", "http://127.0.0.1:8935")
    if urlsplit(url).scheme not in {"http", "https"} or not urlsplit(url).hostname:
        parser.error("ORCHESTRATOR_SERVICE_URL must be an HTTP(S) URL")
    capacity = int(values.get("RUNNER_CAPACITY", "2"))
    try:
        price = Decimal(values.get("RUNNER_PRICE_USD", "1"))
    except InvalidOperation:
        parser.error("RUNNER_PRICE_USD must be a number")
    unit = values.get("RUNNER_PRICE_UNIT", "hour")
    if capacity < 1 or not price.is_finite() or price < 0 or unit not in {"hour", "fixed"}:
        parser.error("Invalid runner capacity or wholesale price")
    # Compose gives vllm this fixed address; empty means the default there too.
    try:
        subnet = ipaddress.IPv4Network(values.get("RUNNER_SUBNET") or "172.16.235.0/24")
        address = ipaddress.IPv4Address(values.get("RUNNER_ADDRESS") or "172.16.235.10")
    except ValueError:
        parser.error("RUNNER_SUBNET must be an IPv4 subnet and RUNNER_ADDRESS an IPv4 address")
    # Docker gives the subnet's first address to its gateway.
    if not subnet.network_address + 1 < address < subnet.broadcast_address:
        parser.error("RUNNER_ADDRESS must be in RUNNER_SUBNET, above its first address")
    # The node grants a private destination by IP[:port] or CIDR, never by hostname: it resolves
    # vllm at each connection and checks the address it gets against these.
    grant = json.dumps([f"{address}:8000"])
    config = (
        "\n".join(
            [
                'DataDir = "/data"',
                'Listen = "unsafe@0.0.0.0:8935"',  # node v1.0.13 binds all interfaces only with unsafe@
                'MetricsListen = "127.0.0.1:8936"',
                "ServiceURL = " + json.dumps(url),
                'RunnerServiceURL = "http://orchestrator:8935"',
                'RunnerConfig = "/etc/livepeer/runners.toml"',
                "RunnerGrants = " + grant,
                "HealthGrants = " + grant,
            ]
        )
        + "\n"
    )
    if args.mode == "onchain":
        address = values.get("ORCHESTRATOR_ADDRESS", "")
        if len(address) != 42 or not address.startswith("0x"):
            parser.error("Set ORCHESTRATOR_ADDRESS for on-chain mode")
        int(address[2:], 16)
        face = int(values.get("TICKET_FACE_VALUE_WEI", "400000000000000"))
        ev = int(values.get("TICKET_EV_WEI", "20000000000"))
        fee_cap = int(values.get("REDEEMER_MAX_FEE_PER_GAS_WEI", "1000000000"))
        # The fee cap bounds redemption cost, so a ticket is never worth less than its gas.
        if fee_cap < 1 or face < fee_cap * REDEMPTION_GAS:
            parser.error("TICKET_FACE_VALUE_WEI must cover REDEEMER_MAX_FEE_PER_GAS_WEI x 250000")
        if not 0 < ev < face:
            parser.error("TICKET_EV_WEI must be positive and below TICKET_FACE_VALUE_WEI")
        win_prob = (2**256 - 1) * ev // face
        config += (
            "\n".join(
                [
                    'Network = "arbitrum-one-mainnet"',
                    "OrchestratorAddress = " + json.dumps(address),
                    'KeystoreFile = "/run/secrets/keystore.json"',
                    'KeystorePasswordFile = "/run/secrets/keystore-password"',
                    'RPCURLFile = "/run/secrets/rpc-url"',
                    'ETHUSDFeed = "0x639Fe6ab55C921f74e7fac1ee960C0B6293ba612"',
                    f'TicketFaceValue = "{face}"',
                    f'TicketWinProb = "{win_prob}"',
                    f'RedeemerMaxFeePerGas = "{fee_cap}"',
                ]
            )
            + "\n"
        )
    runners = (
        "\n".join(
            [
                "[[Runners]]",
                'ID = "vllm"',
                'RunnerURL = "http://vllm:8000"',
                "App = " + json.dumps(values.get("RUNNER_APP", "inference/chat/default")),
                # The gateway routes by this name and excludes runners without it.
                "Metadata = "
                + json.dumps(
                    json.dumps({"model_name": values.get("SERVED_MODEL_NAME", "gateway-model")})
                ),
                'Mode = "single-shot"',
                'Status = "ready"',
                f"Capacity = {capacity}",
                'HealthURL = "http://vllm:8000/health"',
                "HealthCode = 200",
                "[Runners.PriceInfo]",
                # A TOML number: the node reads Price as a json.Number.
                "Price = " + (str(price) if "." in str(price) else str(price) + ".0"),
                'Currency = "usd"',
                "Unit = " + json.dumps(unit),
            ]
        )
        + "\n"
    )
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "orchestrator.toml").write_text(config)
    (args.output / "runners.toml").write_text(runners)
    print("Rendered " + args.mode + " configuration; no services started or funds moved.")


if __name__ == "__main__":
    main()
