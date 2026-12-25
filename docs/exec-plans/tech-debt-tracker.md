# Technical debt and deferred scope

Repository maintainers own these entries. None is represented as implemented behavior.

| Item | Trigger / next action |
| --- | --- |
| Live operational coverage | The inference and multi-user accounting black-box suites pass; load and provider-failure drills remain outside that matrix. A disconnect and a crash [were run by hand](../../live-runner/tests/release-a-live-2026-12-22.md) |
| OpenAPI request bodies | Expose request schemas with protocol-specific validation errors preserved |
| Production resource controls | Before shared hosting: request-body limits, per-tenant concurrency quotas, proxy TLS |
| Observability | Define SLOs, then add metrics, tracing, and validation/failure counters |
| Full protocol semantics | Expand the compatibility matrix and fixture coverage as client requirements appear |
| Schema compatibility | Strict OpenAI tools and structured text validate locally, including non-recursive local references. Recursive/external references and other unsupported JSON Schema keywords remain rejected; Anthropic strict tools remain outside the contract. |
| Realtime after phase 1 | [The plan](completed/realtime.md#phases) describes client secrets for browsers, transcription, prices by audio token, WebRTC and translation: issues [#32](https://github.com/NE-Build-Track/inference-gateway/issues/32) to [#36](https://github.com/NE-Build-Track/inference-gateway/issues/36). Start one when a customer and a runner need it |
| MCP tools in UTF-16 or UTF-32 binary frames | They pass the realtime check that holds MCP tools back. Open: [#31](https://github.com/NE-Build-Track/inference-gateway/issues/31) |
| A renewal the signer can't check ends a session | A signer that fails to read the chain answers `payer funds unavailable`, and Builder Core stops paying for good ([seen once](../../live-runner/tests/realtime-live-2026-12-17.md)). Raise it with Builder Core and the node |
| A freed slot looks busy | Discovery reads each orchestrator every 30 seconds and Builder Core trusts its list, so a one-slot runner is refused for about that long after a session ends ([seen live](../../live-runner/tests/realtime-live-2026-12-22.md)). Open: try the runner anyway, or ask discovery sooner |
| A killed gateway loses the charges that wait | While the database is locked or its disk is full, [charges wait in memory](../design-docs/accounting.md#durable-lifecycle-and-recovery). If the gateway is killed then, reconciliation finds token usage in the engine, but not the time of a voice session or a count of images or characters. Keep them in a file beside the database if this is ever seen |
| A charge can belong to no job | When the signer doesn't answer in time, the clearinghouse can still charge the allowance. Builder Core then can't match the charge, and reports the job's cost as 0 ([seen once](../../live-runner/tests/release-a-main-2026-12-23.md#a-signer-that-didnt-answer), $0.00014). Compare the spent allowance with the reported costs to find it. Raise it with Builder Core |
| Some early disconnects aren't charged | Responses streams report usage only at the end, and Messages streams only their input before it, so leaving early costs the customer nothing or too little ([contract](../product-specs/sdk-alterations.md#a-client-that-leaves-early)). A translated route closes the gap on a runner that reports running totals |
| Live-runner node lock | The bundle still pins the node built from `dfcf033`, which reads `Listen = "0.0.0.0:8935"` and refuses `unsafe@`. v1.0.13 needs `unsafe@0.0.0.0:8935`: change `render.py` with the lock ([node integration](../../live-runner/orchestrator/README.md)) |
| Recordings over 8 MiB | Builder Core limits a request body to 8 MiB; OpenAI takes 25 MB. When [its limit is a setting](https://github.com/NE-Build-Track/livepeer-builder-core/issues/371), raise it with the gateway's own. The Whisper runner took 24.9 MB |
| Client idempotency | Requests are distinct paid operations; add a replay/duplicate-request contract before enabling transparent retries |
| System One acceptance | [Verified offchain on four backends](../../live-runner/tests/clef-backends-2026-11-02.md). Paid decisions, text and image, [passed on 17 December](../../live-runner/tests/sdk-live-2026-12-17.md) on one SGLang runner. The other backends have not been paid |
| System One audio and video | The gateway refuses `audio`, `videos` and `files`, because [some backends ignore them](../../live-runner/tests/clef-backends-2026-11-02.md#audio-and-video) and return a normal answer. Add a per-route setting, as `media_input` does for validated routes, when a deployment proves its model uses them |
| Decision state limits | SGLang cuts long `state` without warning. Other backends are unmeasured. Measure them before relying on long state |
| Native stream outcomes | A native SSE request that was delivered and charged can record the outcome `disconnected`. Charges are correct; the outcome misleads reports. Find where the stream ends early and record success |
| SGLang local media paths | SGLang's image loader opens `file://` and `/path` values, and `--allowed-media-domains` covers only HTTP(S). System One admits only inline images, but native chat bodies are not inspected, so an SGLang vision route may have the same exposure; this path has not been traced end to end. Test and restrict it before admitting one |
| Per-call wholesale versus per-token retail | Decisions are short, so a flat wholesale price can exceed retail at ordinary input rates. Price from real token counts; add a per-call fee only if rates cannot cover it |
| Reporting scale | Request lists page in SQL without a cap. A bucket report still totals its page's rows in Python and fails above 10,000 requests per page; aggregate in SQL if pages grow past that, as `/admin/totals` does |
| Ledger write throughput | One writer thread commits each write separately: about 12 ms per metered request on NVMe and 40 ms on a slow SSD, so metered requests top out near 80 or 25 per second. Batch commits if load approaches that |
| Accounting operations | Automate backups and reconciliation alerts; incomplete usage remains explicit and may require an operator adjustment |
| Additional endpoints | Specify the next capability; add a port and adapters where needed |
| Library extraction | Separate distributions when an external consumer needs independent releases |
| Documentation freshness | Add targeted semantic checks when drift occurs; current checks cover links and required files |
| Slow-client deadlines | Generation waits are timed; a stalled socket send relies on server/proxy behavior |
| Livepeer remaining capabilities | Four text capabilities have live acceptance; guarded sampling/effort/budget/media-input forwarding now has offline SDK coverage. Live probes still leave these unverified or rejected; citations, hosted execution and media output need runner integration; see [capability gaps](livepeer-capability-gaps.md) |
| Extended protocol breadth | Current structured output uses an explicit schema subset; hosted tools cover one web search; media uses documented extensions/fixtures. Expand only with acceptance cases in [the contract](../product-specs/extended-generation.md) |
| Live route availability and model variability | Two configured US-central origins failed TLS verification; excluded locally pending investigation. One parallel-call acceptance assertion failed before a successful follow-up; retain evidence and avoid deterministic tool-selection claims |
| An orchestrator can hide another's runner | With on-chain discovery, a registered orchestrator can report another's runner as full, and the newer report wins. It can't receive that runner's requests. Reported as [livepeer-onchain-discovery#9](https://github.com/NE-Build-Track/livepeer-onchain-discovery/issues/9) |

Models/Responses: Gemma [passed live](../../live-runner/tests/sdk-live-2026-12-17.md) on both route modes on 17 December.
Stored Responses, Anthropic model-list pagination and automatic cross-app retry are not
implemented. Native routes use the endpoints a runner's metadata declares. See the [contract](../product-specs/models-and-responses.md).

Native forwarding is the default, with offline, bounded Qwen3.8 GPU and paid accounting evidence.
Chain finality and production deployment admission remain. Shared-capacity multi-model layouts, compressed payload observation and stateful APIs need
separate work; see the [native record](completed/native-inference-forwarding.md).

Remote GPU acceptance found deployment-specific gaps; see the
[Qwen3.8 results](../../live-runner/tests/qwen38-followup-2026-10-27.md). The node-patch dependency is removed: runner identity now comes only from validated metadata
(Builder Core has no top-level runner ID); the lock pins an unpatched node. SGLang rejects forced tools combined with structured output and
the tested Responses auto combination; Ollama fails forced-tool choice and strict argument
constraints. Endpoint admission is not feature certification. Cached capacity can cause
temporary 503s around cancellation and discovery refresh (15 seconds by default);
load/concurrency acceptance must address this. Four paid calls reconciled expected-ticket
costs; winning-ticket chain finality remains separately observable in the retained paid node.

Builder Core M3 upgrade: done on 29 October (Core `d3df806`, which includes the PR #55 merge
`2134e29`; moved to the M3 merge `1514212` on 2 November to the `v0.2.0` tag `28ae6a9` on 13 November to the hardened `releases/m4` `719378f` on 18 November to `releases/m4` `c180610` on 14 December and to the M4 final `v0.3.0` `55cbce8` on 17 December and to `v0.4.0` `898d4c6` on 19 December and to `v0.4.3` `357f8fe` on 22 December and to `v0.5.0` `4b1737f` on 24 December; upstream SDK; `livepeer/` Node and Batteries); see the
[repin evidence](../../live-runner/tests/m3-upstream-2026-10-29.md). Paid failover is kept: Core
may fail a paid 503, 404 or 409 over to another orchestrator, at most `LPB_MAX_PAID_ATTEMPTS` (2)
paid attempts; set it to `1` to turn paid failover off. Live paid failover between two
orchestrators passed in the [release candidate check](../../live-runner/tests/release-candidate-2026-10-29.md).
The repin run left these open items:

- Capacity cost: after a cancelled stream, the next request can be paid and then refused
  with 503 while discovery still advertises a full slot. Each occurrence wastes one ticket.
  Fix through capacity freshness or reservation.
- Payment-layer statuses: a node payment-challenge failure reaches native clients as 502,
  and a rejected payment as 400, indistinguishable from runtime errors. Classify node-originated
  failures before forwarding, without altering genuine backend bodies.
- Live suites: `test-live-provider.py` and `test-accounting-http.py` require
  `finish_reason: "tool_calls"` for a forced named tool and read Anthropic `thinking` blocks
  as tool calls. Native vLLM returns `stop` and Qwen3 emits thinking blocks. Decide per route
  which semantics each suite asserts.

Builder Core `releases/m4` `c180610` (14 December): the gateway runs every job as one engine actor
and allots it at startup; see the [plan](active/engine-recovery-repin.md). Open items:

- The first start that allots and paid jobs on both route modes
  [passed against Batteries](../../live-runner/tests/sdk-live-2026-12-17.md) on 17 December.
- A spent allowance answers 503 until an operator [adds to it](../product-specs/admin-api.md#the-gateways-allowance).
  The log and the staff portal warn before that, but nobody gets an email. After a
  lost engine database, an unchanged allotment should find the same allocation again
  [at Batteries](../OPERATIONS.md#the-engine-database-with-batteries): try that on a real Batteries, since
  only a fake provider has shown it. With a payment clearinghouse the gateway doesn't start until an
  operator [recovers it](../OPERATIONS.md#the-engine-database-with-a-payment-clearinghouse).
- The `work` role was run against the `builder-engine` clearinghouse on Railway (15–16 December 2026):
  the first start allots there (`201`) and one paid job reached `applied` (`computed_fee_usd`
  0.000119658…, payment signed through the builder-engine signer). Still open: a failed allotment and
  a paid job in each route mode against a clearinghouse.
- Two jobs with one request id created in the same instant are listed in no useful order, so
  accounting could read the older. A repeat arrives as a later HTTP request, so this needs a clock
  that doesn't advance.
- `backends/discovery.py` and `backends/native_selection.py` import `DiscoverySource` and `SelectionPolicy` from
  `livepeer_builder.protocols`, and `backends/realtime_livepeer.py` imports `SessionSocket` from
  `livepeer_builder.api`. The package root exports none of them.
- A runner's metadata may be 1,024 bytes, and each endpoint takes about 125. A typical vLLM runner that declares chat, Responses and
  Messages already uses about 800, so it has room for one more, though vLLM also serves completions and token counting. A second runner entry can declare the
  rest. A shorter form for declaring endpoints would fix it, and every gateway must read that form before runners use it.
- The [image](../product-specs/images.md) and [text endpoints](../product-specs/text-endpoints.md) of release B2 have run only on mock runners. Run a paid check
  of each when a runner on the network declares it.
