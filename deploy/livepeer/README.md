# Livepeer deployment

This directory contains two independent Docker Compose projects. Neither requires another
application checkout. The gateway and the portals are built from this repository; every other image is pulled.

| Project | Components | Persistent state |
| --- | --- | --- |
| `gateway/compose.yaml` | Gateway, discovery, Clearinghouse and payment signer; optionally on-chain discovery and the web portals | User/retail DB, engine DB, payment DB, signer state, and the portals' sessions |
| `orchestrator/compose.yaml` | `livepeer/node` orchestrator and local vLLM | Model cache and orchestrator payment state |

## Gateway configuration and build

From the repository root:

```sh
cp deploy/livepeer/gateway/.env.example deploy/livepeer/gateway/.env
chmod 600 deploy/livepeer/gateway/.env
scripts/build-images.sh
```

The script builds only the gateway unless you name other services. It builds locally, and never publishes. Set `IMAGE_TAG` to name a build, for example
`IMAGE_TAG=my-build scripts/build-images.sh`. Don't use `v0.3.0`: these files are 0.5.0's, and v0.3.0's published images need
settings they no longer have ([upgrading](../../docs/OPERATIONS.md#upgrading-from-v030-to-v040)).

To use the published gateway instead of building it, check out the files at that release's tag, set `IMAGE_REGISTRY=tztcloud` (on
Docker Hub) and `IMAGE_TAG=v0.5.0` in `.env`, and start services with `up --no-build`.

Compose pulls everything else, pinned by digest:

| Services | Image | Source |
| --- | --- | --- |
| Signer, discovery, and the orchestrator project | `livepeer/node:v1.0.13` | livepeer/node `7fafb26` |
| Clearinghouse | `livepeer/clearinghouse`, tagged by commit | livepeer/clearinghouse-batteries `3ce0471` |
| On-chain discovery, optional | `tztcloud/livepeer-onchain-discovery`, tagged by commit | NE-Build-Track/livepeer-onchain-discovery `75a71b5` |

Edit `.env` with your routing and payment settings. `GATEWAY_ACCOUNTING_DB=/data/gateway.db`
enables registry authentication. Leave `GATEWAY_API_KEY` unset in this mode. The gateway runs
every job as one engine actor with one upstream allocation; users and their retail charges remain separate.

For a new payment installation, run `python3 deploy/livepeer/gateway/init-secrets.py` once,
then provide the payer keystore, exact-byte password and RPC URL files described by that
script. It refuses to overwrite a populated secrets directory. Set the engine token and
Fernet secret in `.env`. Keep all generated files private.

```sh
docker compose -f deploy/livepeer/gateway/compose.yaml --profile payment-stack up -d clearinghouse signer
# Only for a NEW grant: explicitly choose the funding amount.
deploy/livepeer/gateway/first-run.sh GRANT_USD [GATEWAY_ALLOTMENT_USD]
docker compose -f deploy/livepeer/gateway/compose.yaml up -d discovery gateway
```

The first-run script creates a funded grant and writes its id as `GATEWAY_TENANT_ID`, with the
gateway's share as `GATEWAY_ALLOTMENT_USD`: the second argument, or the whole grant without one. Keep
some of the grant back if you will run the capability probes, which pay from an allocation of their
own ([operations](../../docs/OPERATIONS.md#capability-probes)). It refuses to run when `GATEWAY_TENANT_ID` is already set. When the
gateway first starts it allots that amount from the grant to its one engine actor, and Builder Core
keeps the payment key encrypted in its own database; `.env` holds no payment key. Later starts move
no money. To allot less than the whole grant, lower `GATEWAY_ALLOTMENT_USD` before the first start;
changing it afterwards does nothing, because the actor is already allotted. The gateway does not
start if the allotment fails: check that the grant exists, holds the amount unallocated, and that
Batteries is reachable with the engine token.
It does not fund the payer's on-chain deposit/reserve. Those require separate operator
actions. Never run two signers using the same payer/state. To use independently managed
payment services, omit the profile and set their reachable `LPB_SIGNER_URL` and
`LPB_BATTERIES_URL` instead. To pay through a payment clearinghouse, use `LPB_ROLE=work` as the end of
`.env.example` shows: the `LPB_BATTERIES_*` values must be empty, and `first-run.sh` doesn't apply,
because the clearinghouse's operator gives you the grant. No external Docker network is required by the manifests.

## Finding orchestrators

The `discovery` service is livepeer/node's `livepeer-discovery`, as Builder Core
expects (its D63); the signer only signs payments. The committed
`gateway/config/discovery.toml` lists example public orchestrator origins in `Nodes`. Replace
those for your deployment. To add the ones registered on chain, see
[below](#orchestrators-registered-on-chain). Discovery queries each
listed origin's `/discovery` every 30 seconds and drops runners without an `observed_at` stamp,
so orchestrators on node v1.0.2 or earlier do not appear. A private address, such as a local
orchestrator, also needs a `Grants` entry. Builder Core keeps a runner's `orchestrator_url`
only when the runner URL is on its orchestrator's origin, so the allowlist
never admits a runner served from another host. `LPB_DISCOVERY_URL` defaults to
`http://discovery:8939/discovery` in Compose and is required: Builder Core does not start
without it. Set it explicitly when using an external discovery service. With `LPB_ROLE=work`, an empty
value selects the payment clearinghouse's own runner list.

Discovery has no Compose healthcheck: its `/readyz` is on a loopback metrics port and reports
only that the process listens. Read `GET /discovery` from the gateway container, or the
gateway's own `/readyz`, to see whether runners arrive. Discovery and gateway share the TLS
trust directory. Do not bypass
TLS verification: public certificates use system trust; intentionally pinned certificates can
be placed in `gateway/config/pinned-certs` and processed with:

```sh
uv run python scripts/prepare-runner-trust.py
```

The generated `gateway/config/runner-trust` directory is mounted alongside system roots.
Create an empty directory there if using system trust only. Expanded Compose output contains
secret values; validate with `docker compose -f deploy/livepeer/gateway/compose.yaml config --quiet`.

### Orchestrators registered on chain

[`livepeer-onchain-discovery`](https://github.com/NE-Build-Track/livepeer-onchain-discovery) reads the active orchestrators
from Arbitrum One and asks each for its runners. It is off by default. When it's on, `discovery` merges its answer with
your own `Nodes`, and the gateway still reads one address.

1. In `.env`, set `LIVEPEER_ONCHAIN_DISCOVERY_RPC_URL` and `COMPOSE_PROFILES=onchain`. If you use the payment stack, write
   `COMPOSE_PROFILES=onchain,payment-stack`.
2. In `gateway/config/discovery.toml`, uncomment `"http://onchain-discovery:8939"` in `Nodes`, and `Grants`. If your Docker gives
   containers other addresses, such as `10.x`, grant that range instead.
3. Start both:

```sh
docker compose -f deploy/livepeer/gateway/compose.yaml up -d --force-recreate discovery onchain-discovery
```

The first read of the chain takes about a minute. If the service or the RPC address stops working, your own `Nodes` keep
serving, and `discovery` logs `discovery refresh failed`.

### Which orchestrators may serve

`GATEWAY_APPROVED_ORCHESTRATORS` is empty by default: any orchestrator that discovery lists may serve a model, if its runner
has the model's app and metadata. With on-chain discovery, that is **anyone who registers**. They can read the prompts
they serve, and they set their own price, up to the signer's limits in `config/signer.toml`.

To limit it, set the origins that may serve. There is no list of banned ones, so to ban one, list the others.

A registered orchestrator can also make another's runner look busy, until
[this is fixed](https://github.com/NE-Build-Track/livepeer-onchain-discovery/issues/9).

## Users, keys and retail prices

Run the CLI in the gateway container so it uses the deployed database:

```sh
docker compose -f deploy/livepeer/gateway/compose.yaml exec gateway gateway users create alice
docker compose -f deploy/livepeer/gateway/compose.yaml exec gateway gateway keys create USER_ID \
  --name development --scopes inference,reports
docker compose -f deploy/livepeer/gateway/compose.yaml exec gateway gateway credits add USER_ID 20 \
  --reason "First top-up" --operation-id alice-1
```

New users are prepaid, so a priced model refuses them until they have credit. Create a user with `--unlimited` to bill
them later instead. See [prepaid balances](../../docs/design-docs/accounting.md#prepaid-balances).

Record the issued secret in your credential store. Use `admin` for a dedicated administrative
key, and `inference` for clients that should not read reports. Set rates deliberately before
serving a model; this example is close to the
[market in December 2026](../../docs/product-specs/catalog.md#example-prices), not a quote:

```sh
docker compose -f deploy/livepeer/gateway/compose.yaml exec gateway gateway prices set \
  --model qwen3.8-27b --version qwen-v1 --currency usd \
  --input-per-million 0.20 --cached-input-per-million 0.05 --output-per-million 1.90
```

To list the models with their first prices in one file, see [the catalog](../../docs/product-specs/catalog.md).

Use a new version for price changes. Other CLI commands include `users list`, `users balance`, `users billing`, `users disable`,
`credits list`, `keys list`, `keys revoke`, `keys rotate`, `prices list`, `prices retire`, `adjust` and `accounting retry`.
Run `gateway COMMAND --help` for arguments. See [accounting](../../docs/design-docs/accounting.md)
for authorization, reporting endpoints, exact monetary semantics and failure recovery.

## The admin API

The same work can be done over HTTP, by an admin UI for example. Set `GATEWAY_ADMIN_PORT=8001` in `.env` and start the
gateway again. Compose publishes that port on the host's loopback address only; keep it off the internet. See
[the admin API](../../docs/product-specs/admin-api.md) for the first key and the endpoints. One of them
[adds to the gateway's allowance](../../docs/product-specs/admin-api.md#the-gateways-allowance) when it runs low.

## The web portals

Two optional services give your staff and your customers [web pages](../../portal/README.md). They need a gateway built from these
files: v0.5.0 lacks the calls they make.

1. Put your name, colours and logo in [`portal/brand`](../../portal/README.md#working-on-it). They become part of the image, so it isn't published: each operator builds their own.
2. In `.env`, set `GATEWAY_ADMIN_PORT=8001`, and start the gateway again.
3. Make a key for each portal. The user they belong to is you, not a customer:

   ```sh
   docker compose -f deploy/livepeer/gateway/compose.yaml exec gateway gateway users create "Portals" --unlimited
   docker compose -f deploy/livepeer/gateway/compose.yaml exec gateway gateway keys create USER_ID --name "Staff portal" --scopes admin
   docker compose -f deploy/livepeer/gateway/compose.yaml exec gateway gateway keys create USER_ID --name "Customer portal" --scopes portal
   ```

4. In `.env`, set the keys, the addresses and the Resend settings, all listed at the end of `.env.example`.
5. Build and start:

   ```sh
   scripts/build-images.sh portal-staff portal-customer
   docker compose -f deploy/livepeer/gateway/compose.yaml up -d portal-staff portal-customer
   ```

**Customers** need an HTTPS address. Have your proxy pass it to `127.0.0.1:8003`, and add each visitor's address to `X-Forwarded-For`. It also needs
an HTTPS address for the API, passed to `127.0.0.1:8000`.
In both, let a request be 8 MB, and pass each answer on as it arrives (`proxy_buffering off` in nginx), or words that a model streams come all at once.

**Staff** pages must stay private. From another computer, use `ssh -L 8002:localhost:8002 YOUR_SERVER` and open `http://localhost:8002`. For a private
HTTPS address instead, set `PORTAL_STAFF_URL`.

**What each container can reach.** The portals share a network with the gateway only, so the one on the internet can't reach the signer
or Clearinghouse. Each gets its own key and nothing else from `.env`.

If a portal doesn't start, `docker compose logs` names the setting that is wrong. The portals can stop without disturbing the gateway.

## Local vLLM orchestrator

Requirements: Docker Compose with GPU device reservations, an NVIDIA GPU with enough VRAM,
NVIDIA Container Toolkit, model-download access and disk space. The default small Qwen model
is a development example. Changing the model may require a different tool parser or image.

```sh
cp deploy/livepeer/orchestrator/.env.example deploy/livepeer/orchestrator/.env
python3 deploy/livepeer/orchestrator/render-config.py --mode offchain
docker compose -f deploy/livepeer/orchestrator/compose.yaml up -d --build
```

The node statically registers the local vLLM HTTP server, checks its health and advertises
`RUNNER_APP`. The vLLM image and the model are pinned, so change `MODEL_REVISION` with `MODEL_ID`.

The node reaches a private address only through a grant, and a grant names an IP address, a subnet
or IP:port, never a hostname: node v1.0.13 refuses to start on `RunnerGrants = ["vllm"]`. So Compose
gives vLLM a fixed address, `RUNNER_ADDRESS` (`172.16.235.10`) on the project network's subnet
`RUNNER_SUBNET` (`172.16.235.0/24`), and the renderer grants that address and port 8000 in
`RunnerGrants` and `HealthGrants`. `runners.toml` still names `vllm`: the node resolves it at each
connection and checks the address it gets against the grant. The default subnet lies outside the
ranges Docker assigns on its own; if another network on the host already uses it, `up` fails with an
overlapping-pool error. Then set both values in `.env`, the address above the subnet's first, which
Docker keeps for itself, and render again.
vLLM is not exposed directly on the host. The orchestrator listens on host
loopback by default. Configure `ORCHESTRATOR_BIND` and `ORCHESTRATOR_SERVICE_URL` for remote
access, with a TLS reverse proxy for public deployment. The advertised address must be
reachable from gateway/discovery containers; their `localhost` is not the host machine.

For gateway routing to this runner, use a translated route, because its metadata names only the model:

```sh
GATEWAY_MODEL_ROUTES='[{"name":"gateway-model","app":"inference/chat/default","mode":"validated"}]'
```

`name` must match the orchestrator's `SERVED_MODEL_NAME`, which the renderer advertises as runner
metadata. Add this orchestrator to `Nodes` in
`gateway/config/discovery.toml`, with a `Grants` entry when its address is private.
The existing gateway payment backend still requires its normal engine/signer configuration even
when the runner is free.

This stack serves vLLM through a validated route. For native chat routes, render a runner from the
[live-runner bundle](../../live-runner/README.md). For decision models, use
[Run Clef-Flash](../../live-runner/runtimes/clef/README.md). Then add the route to the
gateway's `.env`, with its orchestrator in `GATEWAY_APPROVED_ORCHESTRATORS`. See the [native contract](../../docs/product-specs/native-inference.md) and the
[System One deployment steps](../../docs/product-specs/system-one.md#deploy).

### Paid on-chain configuration

Provide `orchestrator/secrets/keystore.json`, `keystore-password` and `rpc-url` with owner-only
permissions. Set an active registered `ORCHESTRATOR_ADDRESS`, the public service URL, and
wholesale `RUNNER_PRICE_USD`/`RUNNER_PRICE_UNIT` in the orchestrator `.env`. Then:

```sh
python3 deploy/livepeer/orchestrator/render-config.py --mode onchain
docker compose -f deploy/livepeer/orchestrator/compose.yaml up -d --build
```

The generated configuration selects Arbitrum One and its ETH/USD feed. Ticket terms come from
`TICKET_FACE_VALUE_WEI`, `TICKET_EV_WEI` and `REDEEMER_MAX_FEE_PER_GAS_WEI`; the renderer derives
the win probability as expected value / face value. A winning ticket must be worth more than
redeeming it costs: rendering fails unless the face value covers the fee cap times 250,000 gas.
A measured Arbitrum redemption used 191,870 gas. The defaults pay 0.0004 ETH with a
one-in-20,000 chance, against a 0.00025 ETH worst-case redemption. Payers send whole tickets and
a fixed-price request keeps no change, so the small 2e10 wei expected value limits overpayment
on a $0.001 request to about 5%. The gateway's signer limits each ticket to
1e11 wei of expected value and a fixed price to $0.01 (`config/signer.toml`), refusing
coarser or costlier terms before payment. Review these and upstream node
requirements before paid deployment. The keystore account
needs gas; the gateway payer needs deposit/reserve. Rendering configuration never registers an
orchestrator, funds accounts or moves money. Keep signing and orchestrator identities separate.
The orchestrator container currently runs as root to read operator-owned 0600 secrets; restrict
host access and map ownership if changing its runtime UID.

## Verification and operations

`make check` is offline. `make test-live` exercises the OpenAI and Anthropic SDKs against a running
gateway using `GATEWAY_TEST_URL`, `GATEWAY_MODEL_NAME` and `GATEWAY_API_KEY`.
`make test-live-sdks` covers the OpenAI, Anthropic and TypeSafe SDKs, System One included, and
`scripts/test-live-realtime.py` covers realtime; see
[operations](../../docs/OPERATIONS.md#live-test-with-each-sdk). The accounting black-box suite is:

```sh
make test-accounting-live
```

Supply `GATEWAY_TEST_KEY_A`, `GATEWAY_TEST_KEY_A2` (same user), `GATEWAY_TEST_KEY_B` (another user),
`GATEWAY_TEST_KEY_ADMIN`, and expected `GATEWAY_TEST_INPUT_RATE`, `GATEWAY_TEST_OUTPUT_RATE`,
`GATEWAY_TEST_CACHED_RATE`. Set `GATEWAY_TEST_EXPECT_PAID=1` to require positive observed costs.
The suite makes 14 inference requests; live calls consume funds. It checks response usage,
retail arithmetic, report totals, user isolation and wholesale evidence. It does not prove
final ticket redemption settlement. Offline CI runs the same HTTP suite with a fake backend.

Use `/healthz` for liveness and `/readyz` for backend readiness. Retain and back up complete
volumes with services stopped. Back up `.env` and `secrets/` with them: `.env` holds `LPB_SECRET_KEY`, and without
it a restored engine database can't be used to pay. The gateway is single-process/single-replica; do not share its
database with another instance. Only the orchestrator deployment requires a GPU. Compose
validation does not establish GPU inference or on-chain readiness; those require operator
hardware/credentials and a separate acceptance run.
