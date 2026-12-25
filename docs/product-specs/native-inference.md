# Pass-through (native) inference routes

Status: the default route mode since 17 December 2026, with offline, bounded GPU and paid accounting acceptance.
Runtime families are **vLLM, Ollama and SGLang**; the first release target is the tested
vLLM configuration, with the other families experimental. Bundles remain candidates pending
release review and deployment approval. No generic feature-parity claim is made.

## Routing and forwarding

A model route forwards the client's original HTTP body: its `mode` is `native` unless it says
otherwise. Set `"mode":"validated"` to translate requests instead, for a runner that speaks only
OpenAI chat or for output the gateway checks itself.
A model cannot mix modes across its routes. Native strict tools, schema references,
reasoning, sampling and generation-specific extensions belong to the backend; the gateway
does not inspect or enforce their schemas. This is a different guarantee from validated mode.

Native routes support the fixed paths `/v1/chat/completions`, `/v1/responses`, `/v1/messages`
and [`/v1/systemone`](system-one.md) only when the runner's metadata declares the requested endpoint
with its known profile. App names are not model identities. Selection checks the configured app,
`model_name`, approved orchestrator, declared endpoint, reported free capacity and discovery
freshness before dispatch. The same policy is installed in
Builder Core selection, so ranking/failover cannot widen eligibility. Each SDK's
[model list](models-and-responses.md#model-lists) includes only the native models eligible for its
endpoints and retains retail-price filtering in registry mode. Calling a model on an endpoint none
of its runners declares returns 400 before payment; a temporary shortage stays 503.

The gateway authenticates and authorizes before dispatch, snapshots the retail price, then
forwards original JSON bytes through Builder Core, apart from the
[documented alterations](sdk-alterations.md). Unknown generation fields and protocol
extension events survive unchanged. Only routing/accounting/state fields are inspected:

- `model` must identify a configured native route; `stream` must be a boolean.
- By default, chat streaming asks the runner for usage, and hides it from a client that didn't ask. With billing on it
  also asks for running totals, and hides those.
- By default, Responses go out with `store: false`, and so does a chat completion that asks to be stored. Background requests, previous-response IDs and
  conversation state are refused. [How the gateway changes SDK requests](sdk-alterations.md) covers
  both, with their reasons and flags.
- System One accepts `images` only as inline image bytes, and rejects `stream: true`, `audio`, `videos`,
  `files`, `assets` and `media_kwargs`, because backends mishandle or ignore them. See its
  [contract](system-one.md).
- Duplicate JSON keys, non-finite JSON numbers, encoded request bodies and query parameters
  are rejected. The one exception is exactly `beta=true` on `/v1/messages`, which the Anthropic SDK's
  `beta.messages` client adds to every call. It is dropped: the job goes to the plain path, and the
  forwarded `anthropic-beta` header names the features.

Request headers use an allowlist: content type, accept, Anthropic version and beta fields.
Customer keys, cookies, hop-by-hop and Livepeer payment headers do not pass to the runner.
An `Idempotency-Key` is ignored: every HTTP request is a new job and may be paid for again.
Native Anthropic version values are backend-owned; validated mode retains its existing
version check. Response status and body are preserved, including backend HTTP errors.
Only approved public response headers pass; gateway request IDs remain authoritative.
Compressed backend responses fail closed because usage observers currently require identity
encoding. Builder Core requests identity encoding. Unary response bodies are bounded to 8 MiB,
or 32 MiB for [images](images.md) and [embeddings](text-endpoints.md), and [speech](speech.md) is passed on as it arrives, without a bound;
SSE observations have bounded frame storage. No wildcard management API is exposed.

## Accounting and lifecycle

The native path binds the gateway request to the Builder Core job before consuming bytes.
Optional null token-detail objects are treated as absent, with zero reported cached tokens.
Messages streams use final cumulative input/cache counts from `message_delta` when
present, retaining `message_start` fields only when not updated. Malformed detail objects
or token counts still fail usage validation. Chat usage may arrive on every chunk
(vLLM's `continuous_usage_stats`): each is a running total, so the last is recorded, also after a
disconnect or a cut stream. A total that falls ends the stream, keeping the last valid one. Runner configuration
enables cache reporting where supported; the gateway does not infer unreported savings.
Read-only observers extract unary or streamed usage for the three generation protocols, including
cached input, and unary usage for System One, where zero output tokens is valid. Measured retail usage is recorded once, and completed transport usage is reported to
Builder Core. Wholesale reconciliation remains separate and does not rerun inference.

Missing or malformed usage does not become a successful measured generation or an invented
charge. Valid Responses `failed`/`incomplete` payloads remain visible unchanged and record a
failed gateway outcome, retaining any measured usage. Builder Core's HTTP-200 transport
outcome is separate from the provider's generation outcome. Non-2xx backend responses retain
their status/body and fail the underlying native job; they do not trigger a gateway retry.
Builder Core still fails over a 503, 404 or 409 to another runner first, as for any job (its
D52, at most `LPB_MAX_PAID_ATTEMPTS` paid attempts); only the answer it stops at is returned.
Forwarded responses with status 400 or above carry `x-should-retry: false`, so default OpenAI
and Anthropic SDK retries do not repeat a paid request. The TypeSafe SDK ignores that header, so its
clients must [disable retries](system-one.md#configure-the-typesafe-sdk).

Deadlines include opening, consuming and delivering the response. Disconnects notify the
backend before owned iterators close. Failures before response headers return a sanitized
protocol error. Failures after headers abort delivery without appending invented SSE events.

## Configure a native route

Example route configuration:

```json
[{"name":"served-model","app":"inference/vllm"}]
```

Supply it in `GATEWAY_MODEL_ROUTES` with `GATEWAY_BACKEND=livepeer`, or put the route and its price in the
[catalog file](catalog.md), which replaces that setting. Existing registry,
price and LPB payment configuration still applies. `name` must equal the runner metadata's
`model_name`. `disable_thinking`, `capabilities`, `upstream_api`, `reasoning_efforts` and `input_media`
shape a translated request, so a native route that sets one stops the gateway from starting.

`GATEWAY_APPROVED_ORCHESTRATORS` is the only admission control, and is empty by default: every orchestrator
discovery returns is admitted, and any runner of the app serves the route once its metadata declares the
endpoint. Set it to limit serving to the origins you trust. Nothing checks the declaration, so
test an orchestrator's runners with the SDKs your clients use before you list it. Changing the list
needs a restart.

The metadata must be a whole `inference_contract: 1` record of at most 1,024 bytes
([schema](../../live-runner/contract/metadata.schema.json)), with each endpoint's path, profile and
usage fields exactly as [published](../../live-runner/contract/profiles.json). A record that only
names its model serves validated routes but no native one, and a record in any other format is ignored.

## Dependency and release status

The gateway pins Builder Core `v0.5.0` (`4b1737f`, 24 December 2026), which includes `2134e29`, the merge of
[NE-Build-Track PR #55](https://github.com/NE-Build-Track/livepeer-builder-core/pull/55).
Core takes the SDK from PyPI as `livepeer-gateway`, recorded in `uv.lock`; the earlier SDK fork
pin (`cd6ed5e`, NE PR #6) is gone. Compose runs the images that `livepeer/` publishes of Node
and Clearinghouse Batteries, pinned by digest. The gateway's own images go to `tztcloud` on Docker Hub; no upstream
Livepeer PR or push is part of this release chain.

See the [runner bundle](../../live-runner/README.md) and
[implementation record](../exec-plans/completed/native-inference-forwarding.md). Paid requests on all four endpoints
[passed on 17 December 2026](../../live-runner/tests/sdk-live-2026-12-17.md). Remaining acceptance
covers the exact runtime deployments, ticket redemption on chain and shared-capacity behavior.

## Input modalities

See [native model inputs](native-inputs.md) for image payload examples, request limits and
the distinction between text, image, audio, video and document inputs. Native forwarding
does not decode media or certify a model capability merely because it accepts JSON.

## Runner identity without a node patch

Bundles place `runner_id` in metadata using the same value as the node registration ID, because the
node doesn't report it in discovery. Builder Core's runners carry none of their own (its D63), and
the gateway neither fills one in nor selects by it: it names a deployment for its operator.

The 1,024-byte metadata bound includes the field; the renderer rejects oversized declarations rather
than truncating them.

The gateway must understand every profile a runner advertises, so `systemone` needs v0.2.0 or later on
SGLang and v0.2.1 or later on any other runtime. v0.3.0 is the exception: it reads only the removed runner contract v1. Use v0.2.3, or a build after v0.3.0.

Native startup requires Core's raw-body, content-type, protocol-header and HTTP-error
request fields plus its response-header stream facade. An incompatible dependency
installation fails before engine creation with a diagnostic to restore the locked
versions. The [28 October review](../references/repository-compatibility-2026-10-28.md) found
M3 `efb9c03` lacked them; the pinned Core has them (see the
[29 October repin evidence](../../live-runner/tests/m3-upstream-2026-10-29.md)).
