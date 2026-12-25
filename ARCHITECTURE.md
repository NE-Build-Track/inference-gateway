# Architecture

On validated routes, the gateway translates the OpenAI and Anthropic conversation protocols into
a small generation contract. On native routes, the default, it forwards the original request, apart from
[three documented changes](docs/product-specs/sdk-alterations.md), and observes usage. System One decisions always use native routes. The gateway owns no conversation history;
clients submit history on every request.

```text
OpenAI clients ────┐
                   ├─ HTTP boundary ─┬─ protocol translators → GenerationService → Fake or LivepeerBackend
Anthropic clients ─┤                 │
                   │                 └─ native forwarding → LivepeerNativeBackend → Builder Core
TypeSafe clients ──┘

OpenAI Realtime ───── WebSocket ────── relay ──→ LivepeerRealtimeBackend → Builder Core session
```

The generation context is the project's core capability. Protocol translation is
supporting code. HTTP serving is generic infrastructure. These are modules in one
application. Identity and retail accounting have durable state in a separate gateway database.

| Module | Responsibility | Allowed dependencies |
| --- | --- | --- |
| `core/models.py` | Messages, tools, generation commands, output events | Standard library |
| `core/backend.py` | Replaceable backend port | Core models |
| `core/supply.py` | Port for the gateway's allowance and the runners found | Standard library |
| `core/accounting.py` | Principal, immutable prices, wholesale observation port | Core, standard library |
| `accounting.py` | Meter validated generation and reconcile accounting | Core, ledger adapter |
| `allowance.py` | Warn before the allowance runs out | Core |
| `adapters/ledger.py` | SQLite identity, retail ledger and dated wholesale projections | Core, standard library |
| `adapters/ledger_writer.py` | Apply ledger writes on one thread, in order | Standard library |
| `adapters/reports.py` | Report formats: two on the public port, the rest on the private one | Core, ledger adapter, FastAPI |
| `adapters/totals.py` | Add up any number of requests inside the database | Core, ledger adapter, answers |
| `adapters/admin_api.py` | The operator's API on the private port: users, keys, balances, prices, requests, allowance, change log | Core, ledger, report and totals adapters, catalog, FastAPI |
| `adapters/portal_api.py` | The customer portal's API on the private port: one customer at a time | Core, ledger, report, totals and model list adapters, FastAPI |
| `adapters/private_api.py`, `answers.py` | What those two share: who may call, errors, and a description of every answer | Core, ledger adapter, Pydantic, FastAPI |
| `backends/supply.py` | Read and add to the allowance, and list the runners found, through Builder Core | Core, configuration, public Livepeer API |
| `backends/builder_api.py` | The Builder Core routes the private port serves, by name | Public Livepeer API, FastAPI |
| `listener.py` | A second port in the same process | Uvicorn |
| `cli.py` | Local user/key/price/adjustment administration | Core, ledger adapter, catalog |
| `core/service.py` | Enforce event order; assemble nonstream responses | Core only |
| `adapters/schemas.py` | Supported external request shapes | Pydantic, core JSON type |
| `adapters/translate.py` | Convert requests and validate tool-result references | Schemas, core |
| `adapters/alterations.py` | Every change made to an SDK's request or its answer, and its flags | Core, standard library |
| `adapters/response_api.py` | Translate the stateless Responses subset | Schemas, core |
| `adapters/responses.py` | JSON and SSE wire encoders | Core, standard library |
| `adapters/model_catalog.py` | Per-SDK model visibility and list formats | Standard library |
| `testing.py` | Reusable deterministic fake | Core, standard library |
| `core/native.py` | Opaque native transport port | Core models |
| `native.py` | Native forwarding lifecycle and usage observation | Core, native usage and alterations adapters |
| `adapters/native_request.py`, `native_usage.py`, `native_http.py` | Inspect the routing envelope, read usage, deliver over ASGI | Core, runner metadata, alterations, ledger adapter, SSE decoder, `native.py` |
| `adapters/runner_metadata.py` | Endpoint profiles and the discovery metadata runners publish | Pydantic, standard library |
| `core/realtime.py` | Live session port | Standard library |
| `adapters/realtime_socket.py` | Admit, relay, limit and charge a client's realtime socket | Core, ledger adapter, Starlette |
| `backends/realtime_livepeer.py` | Hold a runner through Builder Core's sessions, in either connection style | Core, configuration, public Livepeer API |
| `catalog.py` | Read and check the file of models and prices | Configuration, core |
| `backends/native_selection.py` | Which runners may serve a native request, for the backend and Builder Core's selection | Runner metadata, public Livepeer API |
| `backends/recovery.py` | Choose a failed job's client error from Builder Core's `recovery` | Core, public Livepeer API |
| `backends/` | Encode runner requests, decode SSE, call Builder Core, filter discovery | Core, configuration, runner metadata, public Livepeer API |
| `config.py` | Frozen gateway and routing settings | Core, alterations adapter, Pydantic |
| `runtime.py` | Load environment, construct/start/stop the engine | Configuration, catalog, alterations adapter, backends, public Livepeer API |
| `app.py` | Own lifespan, authenticate, enforce deadlines, route and log | All layers |
| `__main__.py` | Process entry point and logging setup | Uvicorn |

Dependency tests enforce the core boundary and prevent adapters from selecting the
backend. The composition root opens the ledger and owns backend/worker lifetimes.
Domain constructors do no I/O. The application uses explicit constructor calls;
a DI container would add a dependency without simplifying this graph.

The process can open two ports. The public one serves customers' SDKs. The private one, off by default, serves
[the admin API](docs/product-specs/admin-api.md), which is an app of its own: the public app never mounts it. With the
Livepeer backend it also serves Builder Core's own API under `/builder`, limited to an allow-list. The
private port opens after the engine and ledger are ready and closes before they stop.

The [portal](portal/README.md) is a separate program with its own packages. It runs as two containers, one for staff and one for
customers, and reaches the gateway only over HTTP. Users, balances and prices stay in the gateway; the portal keeps only sign-in codes and sessions.

One ordered event stream feeds both response modes. Streaming encodes events as they
arrive; nonstreaming accumulates them into a completion. Events are transient output
fragments, not persisted domain events. Request and response IDs provide correlation,
not durable deduplication. Registry mode persists request attribution, measured usage and retail charges. Its
reconciliation worker retries accounting reads/writes, never generation. There is no
response replay cache or message broker. In Livepeer mode,
Builder Core owns its durable job/payment/cost records and failover, including paid failover to another orchestrator (its D52, capped by `LPB_MAX_PAID_ATTEMPTS`).
Gateway request IDs become engine operation references for correlation. Client disconnects
stop reading and preserve the engine's outcome; no application reply is saved.

The inbound adapters protect the core from external vocabulary changes. This costs
translation code and contract tests, but allows either interface to evolve independently.
New endpoint families should get their own command, port where needed, and adapters;
do not force embeddings or stored responses through `Generate`. System One decisions follow this
rule: they use native forwarding and never touch `Generate`.

See [decisions](docs/design-docs/decisions.md), [backend ownership](docs/design-docs/backends.md),
and the [compatibility contract](docs/product-specs/compatibility.md).

See [the Livepeer design](docs/design-docs/livepeer.md) for paid stream lifecycle and bounded tool buffering.

See [accounting](docs/design-docs/accounting.md) for identity, price versions, reporting and recovery.
