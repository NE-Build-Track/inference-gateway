# Quality status

First verified 2026-10-25; the latest paid run was on
[25 December 2026](../live-runner/tests/release-0.6.0-live-2026-12-25.md), the latest of every suite on
[23 December](../live-runner/tests/release-a-main-2026-12-23.md), and the dated entries below are the record. Re-run `make check` after changes; CI runs the same
checks with the lockfile. These are behavior checks, not a claim of complete API parity.

| Area | Evidence | Remaining scope |
| --- | --- | --- |
| Text and tools | Official SDK request/response tests for both protocols | Broader provider feature matrix |
| Streaming | SDK accumulation and real-socket first-delta tests | Slow-client load tests; later interleaved tool blocks are bounded and buffered |
| Failures | Before/after-start failures, deadline, cleanup tests | Live network behavior and tenant capacity policies |
| Isolation | Concurrent requests and dependency/import tests | Tenant policies and resource quotas |
| Maintainability | Ruff, strict source mypy, documentation link checks | Automated semantic documentation drift detection |
| Packaging | Locked environment, wheel/source build, Docker image and offline container smoke | Release automation and deployment artifacts |
| Observability | Correlated logs and response headers | Metrics, traces, operational SLOs |

The fake provides deterministic fixtures, not inference quality or accurate token counts. It
generates schema examples only for strict tools and structured output. Live verification used a shared application allocation, which Builder Core has since removed; the gateway now runs every job as one allotted engine actor, and paid jobs have run in that form (see 17 December below).
Request models define the supported schema; generated OpenAPI request-body coverage is
tracked as debt. See the [debt tracker](exec-plans/tech-debt-tracker.md).

Livepeer tests exercise both SDKs through the adapter, fragmented SSE, malformed responses,
interleaved tool calls, public error mapping, lifecycle failure cleanup, and real Builder Core
services using scripted transports. File-backed SQLite socket tests cover disconnects before
headers, during streaming, and during nonstream collection. They assert paid uncertainty,
closed transport, and released engine slots. Engine failover is checked before and after payment.

The integration verification run passed 104 tests. Both offline image smoke scripts passed;
the Livepeer smoke uses the real engine with scripted transport and networking disabled.

Live black-box acceptance on 2026-10-25 passed all 12 cases against the deployed gateway
and `qwen3.8-27b`: text, forced tool calls, and tool-result follow-ups in JSON and streaming
mode through both official SDKs. This verifies the OpenAI and Anthropic API formats over
Livepeer; it does not test inference hosted by OpenAI or Anthropic. Run `make test-live`
to repeat the matrix. These are paid, opt-in checks with SDK retries disabled.

The first live run exposed a runner returning `stop` for complete forced tool calls. The
adapter now normalizes that outcome after validating the call; regression tests retain
rejection of truncated or malformed calls. The final live run passed after rebuilding the
image. Availability and model behavior can change; this is a dated acceptance result.

Multi-user accounting verification: 2026-10-26. The expanded offline suite passed 129 tests,
including CLI-driven HTTP black-box checks against a separate process, user/key isolation,
rotation and expiry, immutable price versions, exact cached-input pricing, currency grouping,
append-only adjustments, concurrent duplicate writes, migration and restart recovery.
Strict source type checks, formatting, lint and documentation checks passed. Package and
container builds succeeded.

A live HTTP-only run made 14 requests through the registry-enabled gateway: both protocols'
text, tool calls and follow-ups in JSON and SSE, plus a second key and a second user. Response
usage matched request records and provider reports; retail arithmetic matched the configured
immutable price version. Wholesale observations resolved with job correlation. This tests
backend cost evidence, not ticket redemption settlement or the entire shared allocation.
The test uses only public HTTP; key and price provisioning uses the CLI.

Public deployment verification: 2026-10-26. The renamed `inference_gateway` package
passed all 132 offline tests, strict typing, lint, formatting, documentation checks,
and wheel/source builds. The rebuilt container passed readiness and both protocols
in JSON and SSE modes. Gateway and orchestrator Compose configurations validate;
renderer tests cover offchain and onchain configuration. Local vLLM GPU inference
and the new onchain orchestrator have not been exercised on this machine.

The standalone gateway cutover preserved all 14 live acceptance request records,
including retail USD `0.001459000` and wholesale expected-value USD
`0.001564182350730314`. Authenticated HTTP detail/report reads and rejection of
unauthenticated reporting passed after the cutover. Existing payment identities and
immutable historical price labels were retained. The old volumes remain backups.


Extended generation verification: 2026-10-26. `make check` passes with 197 offline tests,
strict typing, lint/formatting and documentation checks. The added contracts cover reasoning,
sampling/stop controls, the documented structured-output schema subset, source citations,
simulated hosted search, interleaved client tools, and image/audio fixtures. Both SDKs consume
JSON and SSE output; tests also cover history, invalid input/output, audio-only responses,
unsupported-feature rejection before Livepeer dispatch, and interleaved generator cleanup.
Probe tests distinguish observed output from inconclusive semantic support and verify cleanup.

Sixteen paid Builder Core probe operations targeted the configured Qwen route: two baselines
(one succeeded, one timed out) and fourteen feature cases. Reasoning, structured JSON, stop
behavior and multiple call indices were observed. Citation annotations and image/audio output
were absent; image/audio input was rejected. Accepted sampling settings and hosted execution
remain inconclusive. See the [gap register](exec-plans/livepeer-capability-gaps.md) for evidence,
limitations and work needed in the Livepeer adapter. A container replacement prevented exporting
temporary probe databases; sanitized stdout and job IDs were retained instead. No production
feature was enabled automatically, and the new gateway code was not deployed by this task.


Livepeer adapter verification: 2026-10-26. `make check` passes with 252 offline tests. The added
checks exercise per-route guards, actual runner request fields, reasoning/text/tool order,
independent interleaving, stop markers across chunk boundaries, structured-output failures and
truncation, both SDKs, and real-engine cancellation/deadlines for all four features. The live
acceptance driver is itself exercised offline with both SDKs and modes.

The live matrix passed 15/16 cases; a separate Anthropic parallel-stream follow-up passed. The
initial assertion's specific cause was not retained, so both results remain in the
[evidence register](exec-plans/livepeer-capability-gaps.md#adapter-acceptance-and-deployment).
This establishes successful API/mode coverage with a documented variability caveat, not
universal model behavior. Initial unpaid TLS connectivity failures were resolved for validation
by restricting selection to existing trusted origins, without bypassing certificate verification.

The accepted image is deployed locally on port 8000 with registry accounting and the four route
capabilities enabled. Two production-mode structured-output smoke requests passed; usage and
single charges match the ledger. Temporary test credentials are revoked/disabled and the isolated
validation server is removed. Engine evidence, request IDs and source/image hashes are retained.
Effort/budget controls, general sampling, citations, hosted execution and media remain unenabled.


The remaining-controls pass added guarded sampling forwarding, per-route reasoning effort levels,
vLLM thinking budgets and explicitly typed image/audio input. SDK JSON/SSE tests verify delivery
through both public APIs, including zero-valued controls and route isolation. These paths remain
disabled in production. The [new raw probe run](references/capability-probes/2026-10-26-remaining-features.json)
and [engine evidence](references/capability-probes/2026-10-26-remaining-jobs.json) cover one baseline
and thirteen feature attempts. They establish transport observations, not stochastic control,
budget enforcement or hosted execution. Missing native citations/audio/images are recorded as
Unsupported Response. Valid media inputs and high effort were rejected by the runner.


Models and stateless Responses now have offline SDK/engine coverage described in the
[contract](product-specs/models-and-responses.md). Gemma passed live on pass-through and
translated routes [on 17 December](../live-runner/tests/sdk-live-2026-12-17.md). Earlier Qwen probe results predate strict metadata routing; they do
not certify the new routing or native Responses transport.

The completed Models/Responses implementation passed 326 tests and the full repository checks.
The candidate Docker image passed isolated fake-backend HTTP smoke tests for Models, Responses
JSON/SSE and a function-result follow-up. Its 34 Python files match the working tree; see the
[build manifest](references/models-responses-build.json). Live verification is deferred at the
user's request. No new image was published and no running service was changed.

Native boundary slice: `make check` passes 446 tests, lint, formatting, typing and docs.
Tests cover raw bytes, expiring admission, real-engine selection, fragmented usage in all
three protocols, cached tokens, errors, cancellation, deadline and pre-body cleanup. These
are offline components; they do not certify the paid raw transport or enable native HTTP
routes. See the [integration boundary](design-docs/native-transport-integration.md).

Native HTTP integration now passes `make check` with 465 tests, including original-body
forwarding for all three endpoints, registry accounting/job correlation, wholesale usage
reporting, HTTP errors, failed/incomplete Responses, expiry, auth, deadline and ASGI
disconnect cleanup. Subsequent GPU/paid evidence is recorded below. Builder Core
PR #55 has since merged as `2134e29`, and SDK PR #6 is closed, superseded by it.

The [27 October GPU run](../live-runner/tests/gpu-acceptance-2026-10-27.md) exercises real
vLLM, SGLang and Ollama through an offchain local node and the native gateway. It found
and fixed optional-null usage details, final Messages input/cache usage updates, and
missing node discovery identity. Runtime-specific strict-tool/combined-output limitations
remain documented. The [Qwen3.8 follow-up](../live-runner/tests/qwen38-followup-2026-10-27.md)
records 180 protocol probes, failure/recovery checks and four paid requests with observed
wholesale costs. Corrected images are published as NE candidates and the node lock is
updated. Chain finality, production load and feature-specific admission remain pending.
Gateway checks pass 472 tests after the usage regressions.

The [vLLM release follow-up](../live-runner/tests/vllm-release-2026-10-27.md) adds three
capacity/cancellation cycles, sequential requests, runtime restart and a fresh paid
gateway. Node race tests pass, including signer/proxy discovery identity. Production
promotion remains gated by review, chain finality and full deployment acceptance.

[Native vision acceptance](../live-runner/tests/vision-acceptance-2026-10-27.md) passes
24 image generation checks plus six malformed-image checks, including paid usage and
retail accounting. `make check` passes 481 tests. These are bounded inline-PNG fixtures,
not certification of every image format or other media.

The [repository compatibility review](references/repository-compatibility-2026-10-27.md)
passes 483 tests on current pins and an isolated latest-M3-plus-native overlay. Plain M3
is not a native-compatible replacement. Discovery Compose/startup wiring is corrected,
with a real local discovery-process regression. No live paid/GPU services were started.

[Metadata identity acceptance](../live-runner/tests/metadata-identity-2026-10-27.md) removes
node PR #1 from the dependency chain. All 500 tests and 36 real unpatched-node transport
checks pass; live GPU/payment acceptance of the new combined deployment remains separate.

The [28 October M3 review](references/repository-compatibility-2026-10-28.md) found that
Core `efb9c03` needed a new native port onto its engine-owned paid runner call: an isolated
full gateway run passed 473 tests and failed 27 native tests. The startup guard rejects that
installation before engine construction. Core PR #55 made the port and merged as `2134e29`.
On 29 October the gateway moved to the later `releases/m3` commit `d3df806`, which includes it
and brings the upstream SDK `2017a80`, and moved Node and Batteries builds to `livepeer/` `main`.
Paid failover stays on (`LPB_MAX_PAID_ATTEMPTS=2`). `make check` passes 532 tests. On 2 November
the gateway moved to the M3 merge `1514212` (repeat rules D57, payment failure reasons D58, paged
job history D59), and a spent allowance became 429 `insufficient_quota` (since 22 December a 503 or 502); `make check` passes 644
tests. Paid
native vLLM acceptance passed on the rebuilt images with exact wholesale reconciliation; see the
[repin evidence](../live-runner/tests/m3-upstream-2026-10-29.md). The
[release candidate check](../live-runner/tests/release-candidate-2026-10-29.md) repeated it on
the image built from `main` and exercised live paid failover between two orchestrators. The repository's
live suites still assume validated-route tool semantics that native vLLM does not meet.

On 18 November the gateway, at runner contract v1 (v0.3.0), moved to Builder Core's hardened `releases/m4`
(`719378f`). Discovery is now livepeer/node `f45d83f`'s `livepeer-discovery` (Core D63), and a runner's
identity comes only from its envelope. `make check` passes 700 tests, including the gateway's engine
reading a node-shaped document from a local server. No paid job has run on this combination: on
18 November no runner on the network declared the v2 chat profiles the gateway selects.

On 14 December the gateway moved to `releases/m4` at `c180610`. Builder Core pays each actor from
its own allocation there (its D82), so the gateway allots one engine actor at startup and runs every
job as it, and it answers a failed job from the engine's `recovery` (its D71). `make check` passes
with the engine's real allotment, failover and failure classification over its test doubles for
Batteries and the runner transport. On 15 and 16 December the `work`
role ran against a payment clearinghouse on Railway: the first start allotted, and one paid job reached
`applied`. With Batteries, the first start that allots and paid jobs on both route modes passed on 17 December.
See the [plan](exec-plans/active/engine-recovery-repin.md).

On 17 December Builder Core published its M4 final release, `v0.3.0` (tag at `55cbce8`), and the
gateway repinned to it from the `0.3.0rc3` candidate. `make check` passes on the new lockfile.

On 19 December the gateway repinned to Builder Core `v0.4.0` (tag at `898d4c6`), costs by payment id. One test
fixture changed; `make check` passes.

On 22 December the gateway moved to the candidate for Builder Core `v0.4.3` (`1b26324`), and every database starts
empty. `make check` passes, and [every paid suite](../live-runner/tests/one-schema-2026-12-22.md) gave the results of
20 December. The same day the pin moved from that commit to the release, `livepeer-builder==0.4.3` (`357f8fe`), whose
code is the same. `make check` passes on it.

On 24 December the pin moved to the release `v0.5.0` (`4b1737f`). The database is the same, and no gateway code changed.
`make check` passes, and so did [the paid suites](../live-runner/tests/release-0.6.0-live-2026-12-25.md) on 25 December, except for
two models without a working runner.

On 24 and 25 December the [portals](../portal/README.md) ran against the real network, with a gateway built from their branch on Builder Core `v0.4.3`
and a stand-in for Resend. From the playground, chat, Responses, speech, transcription, translation and one System One decision were answered and charged. Voice calls connected, transcribed the
speech and were charged by the minute, but on 24 December the one realtime runner on the network failed every answer, for speech and typed text alike. The run found that finished chats were recorded as `disconnected`; the
fix passed on 25 December, with six paid chats. No real email has been sent.

On 22 and 23 December release A was run live: prepaid balances, prices in the database, the admin API and Builder Core's API on
a private port. Every paid suite passed on [the merged code](../live-runner/tests/release-a-main-2026-12-23.md), except for the
tool-call cases that native vLLM is known not to meet. The run also met a dropped runner connection and a signer that
didn't answer.

On 23 December [text to speech](../live-runner/tests/speech-live-2026-12-23.md) was run live on one runner, in all six formats and
with texts up to 4,000 characters. Every charge matched the balance.

On 23 December [transcription and translation](../live-runner/tests/transcription-live-2026-12-23.md) were run live on one runner, in
every format and with recordings up to 508 seconds. The subtitles were the same as the runner's own, and every charge
matched the balance.

The same day [release B1](../live-runner/tests/release-b1-live-2026-12-23.md) was run live as a whole: chat, Responses, Messages,
speech, transcription, translation, voice and the model lookup, for one customer, with the charges matching the balance.
Decisions weren't covered, as no Clef runner was available.

The three image and seven [text endpoints](product-specs/text-endpoints.md) of release B2 pass on [mock runners](../live-runner/mock/README.md), directly and through livepeer/node v1.0.13 running
offchain: `make test-mock` ran 10 of 10 checks on 23 December. With images, speech, transcription and a live voice call of the
playground added, it ran 15 of 15 on 24 December. No paid request has used any of the ten.

On 20 December the local orchestrator project started on node v1.0.13 (`7fafb26`) for the first time,
offchain, with a CPU stand-in for vLLM at its fixed address. Before, the node refused the rendered
`RunnerGrants = ["vllm"]`. The node marked the runner healthy, listed it in `/discovery`, and passed a
chat request to the stand-in. With the runner URL still naming `vllm` and a grant naming another
address, the node never called the stand-in, so it checks the address it resolves. A rendered vLLM
live-runner bundle passed the same way on a node built from its lock's `dfcf033`. GPU inference and
the on-chain orchestrator remain unexercised.

On 17 December the gateway stopped using the live runner standard and went back to
`inference_contract: 1` metadata ([decision](design-docs/decisions.md#the-live-runner-standard-removed)).
`make check` passes with a test on the Qwen runner's own discovery record of that day: it is eligible
for validated chat and for all three native chat endpoints.

On 17 December the gateway went back to the old runner format and made pass-through the default. The OpenAI,
Anthropic and TypeSafe SDKs then [passed on the live network](../live-runner/tests/sdk-live-2026-12-17.md), with
paid jobs on all four endpoints through Batteries and the cost reconciled exactly.

The same day [realtime sessions ran live](../live-runner/tests/realtime-live-2026-12-17.md) with three OpenAI SDK clients on the
one runner that offers them, with models and prices from the catalog file.

System One and per-SDK model lists pass `make check` with 589 tests, including round trips and model
lists through the real `typesafe-sdk`, OpenAI and Anthropic clients and one decision through Builder
Core's real engine with a scripted transport. See the [plan](exec-plans/completed/system-one-route.md).

The [backend comparison](../live-runner/tests/clef-backends-2026-11-02.md) ran Clef-Flash decisions, with
and without images, through the v0.2.1 image on SGLang, vLLM, llama.cpp and Ollama, and each passed all
37 checks, including one exact retail charge per decision. The node ran offchain. Paid decisions passed
on 17 December on one SGLang runner. `make check` passes 638 tests.

Report reads use indexes, page in SQL and run in worker threads. On a synthetic ledger of 7,919
requests, a request-list page fell from 7.2 s, with the event loop frozen throughout, to 0.015 s, and
the longest freeze during any report to 0.026 s. Reconciliation now stops refreshing settled
requests, and finds a job without a saved ID by searching near the request's admission time. Ledger
writes run on one thread; with the ledger on a slow SSD, the median event-loop freeze during metered
requests fell from 44 ms to 0.2 ms. Native requests log their completion. `make check` passes
672 tests. See the [plan](exec-plans/completed/ledger-event-loop.md).
