# Inference Gateway

[![Checks](https://github.com/NE-Build-Track/inference-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/NE-Build-Track/inference-gateway/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

OpenAI-, Anthropic- and System One-compatible APIs with pluggable backends, multi-user access,
and separate retail and wholesale accounting.

## Motivation

Agent applications should be able to change inference infrastructure without replacing
all their client integrations. Operators also need to know who used the service, what
they charged that user, and what the backend charged them. Those are different records.

Inference Gateway provides the OpenAI and Anthropic formats over a shared generation contract,
and forwards native requests, including System One decisions, to runners that speak them directly.
It ships with a deterministic fake for development and a Livepeer Builder Core adapter for paid
inference. Using the Anthropic interface does not imply that the underlying model is Claude;
each interface uses the configured backend and model route.

## Supported APIs and SDKs

| SDK | Base URL | Inference endpoints | Authentication | Live evidence |
| --- | --- | --- | --- | --- |
| OpenAI (`openai` 3.74.1) | `http://host/v1` | `POST /v1/chat/completions`, `POST /v1/responses` | `Authorization: Bearer` | Paid, on vLLM |
| OpenAI Realtime (`openai` 3.74.1, and its beta client) | `http://host/v1` | `GET /v1/realtime`, a WebSocket | `Authorization: Bearer` | Paid, on one runner |
| OpenAI speech (`openai` 3.74.1) | `http://host/v1` | `POST /v1/audio/speech` | `Authorization: Bearer` | Paid, on one runner |
| OpenAI transcription (`openai` 3.74.1) | `http://host/v1` | `POST /v1/audio/transcriptions`, `POST /v1/audio/translations` | `Authorization: Bearer` | Paid, on one runner |
| OpenAI images (`openai` 3.74.1) | `http://host/v1` | `POST /v1/images/generations`, `/edits`, `/variations` | `Authorization: Bearer` | [Mock runners](live-runner/mock/README.md) only |
| [Embeddings, decisions, moderation, completions, compaction, token counting](docs/product-specs/text-endpoints.md) | `http://host/v1` | `POST /v1/embeddings`, `/decisions`, `/moderations`, `/completions`, `/responses/compact`, `/responses/input_tokens`; Anthropic `/messages/count_tokens` | As the SDK sends | Mock runners only |
| Anthropic (`anthropic` 2.23.0) | `http://host` | `POST /v1/messages` (translated routes require `anthropic-version: 2023-06-01` or `2026-10-21`) | `Authorization: Bearer` or `x-api-key` | Paid, on vLLM |
| TypeSafe System One (`typesafe-sdk` 0.7.6) | `http://host` | `POST /v1/systemone` | `Authorization: Bearer` | Paid, on SGLang |

The versions are the ones the test suite runs against, recorded in `uv.lock`. The paid runs used earlier ones:
`openai` 3.52.0, `anthropic` 0.125.0 and `typesafe-sdk` 0.7.5. Each API supports a
[documented subset](docs/product-specs/compatibility.md) of its provider's features. System One is
for decision models such as Cloudflare Clef, which answer typed questions with probabilities and
generate no text. It works only on [native routes](docs/product-specs/system-one.md), so the fake
backend rejects it.

| Other endpoints | Purpose | Access |
| --- | --- | --- |
| `GET /v1/models`, `GET /v1/models/{model}` | The models the calling SDK can use, or one of them, in its format; see [model lists](docs/product-specs/models-and-responses.md#model-lists) | Any inference key |
| `GET /healthz`, `GET /readyz` | Liveness and backend readiness | None |
| `GET /v1/organization/usage/completions`, `GET /v1/organization/costs` | OpenAI-shaped reports | Registry mode; see [accounting](docs/design-docs/accounting.md) |
| `/admin/...` and the Anthropic-shaped reports | Users, keys, balances, prices, requests and margins | On a [private port](docs/product-specs/admin-api.md), with an admin key |

## Capabilities and limits

- Text, SSE streaming, tool calls and tool-result follow-ups through the OpenAI and Anthropic APIs.
- Decision models through the System One API, with text and inline images.
- [Live voice sessions](docs/product-specs/realtime.md) through OpenAI's Realtime API, charged by the minute.
- [Text to speech](docs/product-specs/speech.md) through OpenAI's API, charged by the character.
- [Transcription, translation and subtitles](docs/product-specs/transcription.md) through OpenAI's API, charged by the minute.
- [Images](docs/product-specs/images.md) through OpenAI's API, charged by the image; no runner on the network to sell yet.
- [One catalog file](docs/product-specs/catalog.md) for models, runner apps and prices.
- Multiple users and scoped API keys, with [prepaid balances](docs/design-docs/accounting.md#prepaid-balances).
- [An admin API](docs/product-specs/admin-api.md) on a private port, and a local CLI, for users, keys, balances and prices.
- [Web pages](portal/README.md) for your staff and customers, optional, with sign-in by email and a playground for every endpoint.
- A warning before the [allowance](docs/OPERATIONS.md#the-gateways-allowance) that pays for all requests runs out.
- Versioned retail rates, cached-input accounting, append-only charges and adjustments.
- Backend wholesale evidence, correlated jobs and durable accounting reconciliation.
- Provider-shaped usage/cost reports with user isolation and administrative reporting.

This is a documented compatibility subset. The gateway and deterministic fake also support
reasoning, additional sampling controls, structured output, citations, simulated hosted search,
interleaved tool calls and image/audio fixtures. See the [extended feature contract](docs/product-specs/extended-generation.md)
for native fields and gateway extensions. Translated routes (`"mode":"validated"`) can explicitly enable structured
output, reasoning on/off, stop controls and parallel tools. Pass-through routes forward these fields, and the runner decides. Image input has passed paid checks on a vLLM
route. Additional guarded adapter paths cover sampling, reasoning effort/budgets and audio input; they
remain unverified and disabled locally. Citations,
hosted search and media output have fake contracts only.
A [stateless Responses subset and per-SDK model lists](docs/product-specs/models-and-responses.md)
are also implemented. A pass-through route needs the runner's full `inference_contract: 1` metadata, and a translated
one only its `model_name`.
The gateway does not execute tools,
take card payments or replay generated responses. See the
[compatibility contract](docs/product-specs/compatibility.md).

## Pass-through by default

A Livepeer route forwards the SDK's own message to a runner that supports that SDK's format, on
**vLLM, Ollama or SGLang**. The gateway [changes three things on purpose](docs/product-specs/sdk-alterations.md):
it asks for token usage on streamed chats so they can be billed, asks for running totals so a client that leaves
early is billed too, and tells runners not to store responses. Each has a flag. For a runner that speaks only OpenAI chat, a route with
`"mode":"validated"` translates instead.
[System One decisions](docs/product-specs/system-one.md) use this path. The gateway uses any runner of the
route's app that declares System One, and `GATEWAY_APPROVED_ORCHESTRATORS` can limit which operators serve.

The [native contract](docs/product-specs/native-inference.md) describes configuration and
limits. The [live-runner bundle](live-runner/README.md) supplies candidate manifests,
pinned images and readiness checks. The [Qwen3.8 acceptance report](live-runner/tests/qwen38-followup-2026-10-27.md)
records GPU tests on all three engines and four paid calls with reconciled wholesale costs.
Chain finality and production admission remain pending. Builder Core is pinned to `v0.5.0`
from PyPI, which brings the Python SDK; Node and Clearinghouse Batteries come from `livepeer/`.

## Quick start

Install Python 3.12+ and [uv](https://docs.astral.sh/uv/), then:

```sh
git clone https://github.com/NE-Build-Track/inference-gateway.git
cd inference-gateway
uv sync --locked
uv run python -m inference_gateway
```

This starts the fake backend on `127.0.0.1:8000`. Local startup has no authentication
unless configured. No GPU, payer account or provider credentials are needed for this mode.
The Python package is `inference_gateway`; the installed CLI is `gateway`.

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"fake-model","messages":[{"role":"user","content":"hello"}]}'
```

The fake returns `Echo: hello`. Its usage counts are synthetic and suitable only for tests.

## SDK clients

```python
from openai import OpenAI
from anthropic import Anthropic

openai = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="local", max_retries=0)
reply = openai.chat.completions.create(
    model="fake-model", messages=[{"role": "user", "content": "hello"}]
)
print(reply.choices[0].message.content)

anthropic = Anthropic(base_url="http://127.0.0.1:8000", api_key="local", max_retries=0)
with anthropic.messages.stream(
    model="fake-model",
    max_tokens=128,
    messages=[{"role": "user", "content": "hello"}],
) as stream:
    for text in stream.text_stream:
        print(text, end="", flush=True)
```

Use a CLI-issued secret instead of `local` in registry mode. Configure the public model
name for live inference. SDK retries are disabled here because another HTTP request can
start another paid generation. To see usage on an OpenAI stream, pass
`stream_options={"include_usage": True}`.

Decision models need a native route and these TypeSafe settings. That SDK ignores the gateway's
`x-should-retry` header, and the gateway rejects its compressed bodies:

```python
from typesafe_sdk import Noul, RetryPolicy, TypeSafeClient

decisions = TypeSafeClient(
    base_url="https://your-gateway",
    api_key="your-gateway-key",
    model="Cloudflare/clef-flash",
    retry=RetryPolicy(max_retries=0),
    compression=False,
)
result = decisions.system_one(
    state="The parcel arrived damaged.",
    questions={"needs_help": Noul(instructions="Does the customer need help?")},
)
print(result.nouls["needs_help"].noul)
```

## Architecture

```mermaid
flowchart LR
    O[OpenAI clients] --> H[HTTP authentication and protocol adapters]
    A[Anthropic clients] --> H
    T[TypeSafe clients] --> H
    H --> G[Generation service]
    H --> V[Native forwarding]
    G --> F[Fake backend]
    G --> L[Livepeer adapter / Builder Core]
    V --> L
    H --> R[Gateway identity and retail ledger]
    L --> N[Orchestrator and inference runner]
    L --> W[Backend wholesale accounting]
    W --> P[Reconciled reporting projections]
    R --> Q[Authorized reporting APIs]
    P --> Q
```

One gateway process owns a durable SQLite identity/retail database. Builder Core owns
its separate job/payment database. Retail charges use configured price versions;
wholesale costs retain backend evidence and uncertainty. Reconciliation never retries
inference. Validated routes translate requests through the generation service; native routes
forward the client's message, with [three documented changes](docs/product-specs/sdk-alterations.md), and read usage. See [architecture](ARCHITECTURE.md) and
[accounting](docs/design-docs/accounting.md).

## Configuration

| Setting | Purpose |
| --- | --- |
| `GATEWAY_BACKEND` | `fake` locally; `livepeer` in deployment |
| `GATEWAY_ACCOUNTING_DB` | Enables registry authentication and durable retail accounting |
| `GATEWAY_API_KEY` | Optional legacy shared key; cannot be combined with registry mode |
| `GATEWAY_ALLOW_UNAUTHENTICATED` | `true` lets `livepeer` start with neither of the two above; local use only |
| `GATEWAY_TENANT_ID` | Required for Livepeer, which refuses to start without it: the id of the grant that pays for its jobs |
| `GATEWAY_ALLOTMENT_USD` | Required for Livepeer: what the gateway's engine actor is allotted from that grant |
| `GATEWAY_ALLOWANCE_WARNING_USD` | How little may be left of the [allowance](docs/OPERATIONS.md#the-gateways-allowance) before the gateway warns; a fifth of the allotment by default |
| `GATEWAY_CATALOG_FILE` | [One file](docs/product-specs/catalog.md) with every model, its runner app and its price; replaces `GATEWAY_MODEL_ROUTES` |
| `GATEWAY_ADMIN_PORT`, `GATEWAY_ADMIN_HOST` | Open [the admin API](docs/product-specs/admin-api.md) on a private port; off by default |
| `GATEWAY_REALTIME_SESSIONS_PER_USER`, `GATEWAY_REALTIME_MAX_SESSIONS` | [Realtime sessions](docs/product-specs/realtime.md) open at once, for one customer (1) and in all (16) |
| `GATEWAY_MODEL_ROUTES` | Public model names, each with the `app` its runners register under, `mode` and optional list details |
| `GATEWAY_MODEL_NAME`, `GATEWAY_CHAT_APP` | The single route's model and runner app, used when `GATEWAY_MODEL_ROUTES` is empty |
| `GATEWAY_ADD_STREAM_USAGE`, `GATEWAY_ADD_RUNNING_USAGE`, `GATEWAY_FORCE_STORE_FALSE` | Turn off a [change to SDK requests](docs/product-specs/sdk-alterations.md); all default to `true` |
| `GATEWAY_TIMEOUT_SECONDS` | Generation deadline; defaults to 300 seconds |
| `GATEWAY_APPROVED_ORCHESTRATORS` | Orchestrators whose runners may serve requests; empty trusts every one discovery lists |
| `LPB_DISCOVERY_URL` | Runner inventory endpoint, separate from the signer; required unless `LPB_ROLE=work`, which defaults to the clearinghouse's list |
| `LPB_*` | Builder Core configuration and upstream payment credentials |

Registry mode fails closed until keys and prices are provisioned. For example:

```sh
export GATEWAY_ACCOUNTING_DB="$PWD/gateway.db"
uv run gateway users create alice   # Prepaid: a model with a price needs credit first
# Use the returned USER_ID. The following command prints the new secret once.
uv run gateway keys create USER_ID --name development --scopes inference,reports
uv run gateway prices set --model fake-model --version development-v1 \
  --input-per-million 0 --output-per-million 0
uv run python -m inference_gateway
```

The example's model is free, so Alice needs no credit. For a priced model, add some with `gateway credits add`, or
create the user with `--unlimited`; see [prepaid balances](docs/design-docs/accounting.md#prepaid-balances).

The CLI also supports revocation, rotation, expiry, user disabling, adjustments and
reconciliation redrive. See [operations](docs/OPERATIONS.md) and the
[configuration/accounting reference](docs/design-docs/accounting.md).

## Build and deployment

```sh
make check
uv build
scripts/build-images.sh                      # inference-gateway:local
IMAGE_TAG=my-build scripts/build-images.sh   # inference-gateway:my-build
```

The script builds locally and never publishes. To run a published release instead, see the
[deployment guide](deploy/livepeer/README.md). `main` is version 0.6.0 and needs other settings than
v0.3.0, so don't tag a build of it `v0.3.0` or run the published v0.3.0 images with its files; see
[upgrading](docs/OPERATIONS.md#upgrading-from-v030-to-v040).

Two independent Compose deployments live under [deploy/livepeer](deploy/livepeer/README.md):

- **Gateway:** API service, embedded Builder Core, discovery, Clearinghouse and payment signer, and optionally the web pages.
- **Orchestrator:** `livepeer/node` and local vLLM, with explicit off-chain/on-chain configuration.

Each deployment has its own configuration, secrets and persistent volumes. No sibling
application checkout is required. The other Livepeer services are published images, pinned by digest;
model weights, GPU drivers, operator credentials, RPC access and funding remain external
prerequisites. A GPU is required for the supplied vLLM configuration. Neither funding nor
image publication happens implicitly.

## Development conventions

Keep the core framework-independent. Inject dependencies explicitly, translate wire formats
at adapters, preserve cancellation, and keep accounting retries separate from generation.
Never log prompts, tool arguments, credentials or raw upstream error bodies. Add behavior
and compatibility tests when contracts change; update the relevant documentation with them.

`make check` runs lint, formatting, strict typing, offline tests and documentation checks.
It includes a separate-process HTTP black-box suite. The web pages have [their own checks](portal/README.md#working-on-it). Paid acceptance is opt-in through
`make test-live`, `make test-live-sdks`, `make test-accounting-live` and `scripts/test-live-realtime.py`; see the deployment guide for credentials.
Verification results and limits are recorded in [quality status](docs/QUALITY.md).

## Contributing

Contributions are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md), follow the
[Code of Conduct](CODE_OF_CONDUCT.md), and use the issue/PR templates. Security issues
should follow [SECURITY.md](SECURITY.md). The project is licensed under [MIT](LICENSE).

Related repository upgrades must preserve native transport. The
[28 October compatibility review](docs/references/repository-compatibility-2026-10-28.md)
found that native transport had to move into Core after M3 moved the paid call there. Core PR
#55 did that and merged as `2134e29`. The gateway pins Builder Core `v0.5.0` (24 December 2026), which includes it; Core takes the Python SDK from PyPI
(`livepeer-gateway`), and the payment stack runs Builder Core `v0.4.3`'s dev-stack pins, set in Compose:
Clearinghouse Batteries at `3ce0471`, and the signer and discovery from livepeer/node `7fafb26` (v1.0.13). Discovery
is that commit's `livepeer-discovery` (Core D63). The local orchestrator project runs the same Node image. The
[29 October repin evidence](live-runner/tests/m3-upstream-2026-10-29.md) records the tested
combination. Use the locked dependencies (`uv sync --locked`).
