# Native inference forwarding

Status: complete, and the default route mode since 17 December 2026
([decision](../../design-docs/decisions.md#pass-through-by-default)), which supersedes three points below: validated
routes are no longer the default, and the gateway now asks for stream usage and sets `store: false` itself. Checking
the released runner bundle and publishing images are tracked in the
[publication plan](../active/upstream-repin-publication.md).
Supported backend families are vLLM, Ollama and SGLang. The user has authorized isolated
GPU acceptance on a remote RTX 5090, with the runner/node and gateway local.
The existing development stack stays stopped. Publish only to NE-Build-Track
forks; do not push branches or create PRs in upstream Livepeer repositories.

## Acceptance and implementation

- [x] Shared candidate runner metadata, endpoint/usage profiles, pinned manifests and readiness.
- [x] Public raw transport boundary separate from the validated generation event contract.
- [x] Original request/response bytes and safe protocol headers; unknown generation fields survive.
- [x] Explicit native route mode, model/endpoint/deployment admission and expiry before payment.
- [x] Authentication, retail price snapshot, job binding and existing catalog price filtering.
- [x] Read-only unary/SSE usage observation and wholesale usage reporting without replaying inference.
- [x] Errors, incomplete/failed responses, deadline, cancellation and generator cleanup.
- [x] Existing validated routes retain their default behavior.
- [x] Review/merge NE dependency and gateway PRs; repin accepted revisions as needed.
- [x] Limited offchain GPU matrix for three runtime families, using a patched local node.
- Moved to the [publication plan](../active/upstream-repin-publication.md): verify the complete released runner bundle.
  The node discovery fix is no longer needed.
- [x] Paid-path acceptance on vLLM; see the [release candidate check](../../../live-runner/tests/release-candidate-2026-10-29.md).

GPU acceptance compares direct runtime calls with calls through the local node, real
Builder Core/SDK transport and gateway. It checks catalog identity, unary/SSE usage,
strict schemas, local references, tools combined with structured output, and retail/job
accounting. Backend rejections are recorded as Unsupported Response, not translated into
successful responses. Split-host test artifacts have their own deployment identity and
temporary test approvals; they do not promote the standard candidate bundle.
See the [GPU report](../../../live-runner/tests/gpu-acceptance-2026-10-27.md) for runtime
limitations, persistent caches and the exact scope. Gateway checks now pass 472 tests.

The [native contract](../../product-specs/native-inference.md) defines current behavior.
The [design](../../design-docs/native-inference-routing.md) records the direction and wider
acceptance targets; the [integration boundary](../../design-docs/native-transport-integration.md)
records implementation ownership and the dependency review chain.

## Verification

Runner scaffold: all three generated Compose configurations validate using explicit fixture
model pins. No model downloads or services were started. See the
[scaffold record](live-runner-scaffold.md).

Gateway: `make check` passes 465 tests, plus lint, formatting, typing and documentation.
Tests include native HTTP bytes, accounting, failures, expiry, auth, deadlines and ASGI
client disconnects. Wheel/sdist and local `ne-build-track/inference-gateway:native-review`
image build successfully. This image has not replaced a published release.

Builder Core [NE PR #55](https://github.com/NE-Build-Track/livepeer-builder-core/pull/55)
merged into `releases/m3` as `2134e29` (28 October), rebuilt on Core's own paid runner call
(D53, D56). SDK [NE PR #6](https://github.com/NE-Build-Track/livepeer-python-gateway/pull/6) is
closed, superseded by it. The gateway now pins the later `releases/m3` commit `d3df806`, which
includes it and pins the SDK to upstream `2017a80`, with no fork. Under `return_http_errors`,
Core fails over on 503, 404 and 409 like a default call, and returns only the answer it stops
at (D56).

On 28 October: Mike's startup guard and M3 review are kept, with their conclusions marked
resolved. Paid failover stays on, with `LPB_MAX_PAID_ATTEMPTS=2` set explicitly in Compose and
`.env.example`. A job Core leaves `uncertain` is now a 502 on both validated and native routes, not a
503 "unavailable" or "could not start". Batteries and node build from upstream `livepeer/*`.
Combined GPU/payment acceptance ran on 29 October on `d3df806`; see the
[upstream repin plan](../active/upstream-repin-publication.md).

## Decisions and remaining limits

- Require chat stream usage opt-in instead of silently rewriting the body (superseded).
- Require Responses `store: false` (superseded); reject stateful/background/query extensions.
- Selection binds app, model, declared endpoint and approved orchestrator. Approvals per runner were
  dropped on 17 December 2026 ([decision](../../design-docs/decisions.md#the-live-runner-standard-removed)).
- Metadata remains a candidate declaration; the generated node stays offchain on loopback until
  explicit deployment acceptance and promotion. No automatic certification command is shipped.
- Backend strictness belongs to native mode; existing gateway strict validation stays in
  validated mode. Native incomplete/failed provider payloads remain visible and retain usage.
- Reject encoded responses pending a decoding/observation profile. Shared physical capacity,
  automatic evidence refresh and stateful APIs need separate work.

The [GPU follow-up](native-gpu-followup.md) records the later 472-test check, three-engine
Qwen3.8 matrix, four paid calls and published NE candidate images. The node lock now
includes the discovery identity fix. Chain finality and production admission remain open.

Superseding the earlier node-patch requirement: [metadata runner identity](metadata-runner-identity.md)
takes IDs from metadata in this gateway; Builder Core has no top-level runner ID. The current node lock is unpatched; node PR #1 is optional.
