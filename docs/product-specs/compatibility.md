# Compatibility contract for translated requests

A Livepeer route passes the SDK's message through by default, and this contract doesn't apply to it: see
[how the gateway changes SDK requests](sdk-alterations.md). It covers the fake backend and routes with
`"mode":"validated"`, where the gateway translates.

Status: implemented subset, verified against the SDK versions in `uv.lock`.
Compatibility means the listed request and response flows work with those SDKs.
It does not mean every provider feature or every agent application is supported.

## Interfaces

| Interface | Route | Version/header behavior |
| --- | --- | --- |
| OpenAI Chat Completions | `POST /v1/chat/completions` | Bearer key when local authentication is enabled |
| Anthropic Messages | `POST /v1/messages` | Requires `anthropic-version: 2023-06-01` or `2026-10-21`; `x-api-key` or Bearer key when enabled; see [Anthropic versions](#anthropic-versions) |
| Model list and lookup | `GET /v1/models`, `GET /v1/models/{model}` | Format and contents follow the calling SDK; see [model lists](models-and-responses.md#model-lists) |
| OpenAI Responses | `POST /v1/responses` | Stateless text/image/function subset; Bearer authentication |
| System One | `POST /v1/systemone` | Native routes only; Bearer authentication; text and inline images; see the [System One contract](system-one.md) |
| OpenAI Realtime | WebSocket `/v1/realtime` | Realtime routes only; Bearer authentication; see [realtime sessions](realtime.md) |
| OpenAI speech | `POST /v1/audio/speech` | Native routes only; Bearer authentication; see [text to speech](speech.md) |
| OpenAI transcription | `POST /v1/audio/transcriptions`, `/v1/audio/translations` | Native routes only; Bearer authentication; see [transcription](transcription.md) |
| OpenAI images | `POST /v1/images/generations`, `/v1/images/edits`, `/v1/images/variations` | Native routes only; Bearer authentication; tested on mock runners only; see [images](images.md) |
| OpenAI embeddings, decisions, moderation, completions, compaction and token counting | `POST /v1/embeddings`, `/v1/decisions`, `/v1/moderations`, `/v1/completions`, `/v1/responses/compact`, `/v1/responses/input_tokens` | Native routes only; Bearer authentication; tested on mock runners only; see [text endpoints](text-endpoints.md) |
| Anthropic token counting | `POST /v1/messages/count_tokens` | Native routes only; `x-api-key` or Bearer key; tested on mock runners only; see [text endpoints](text-endpoints.md) |
| Liveness | `GET /healthz` | Unauthenticated; returns `{"status":"ok"}` |
| Readiness | `GET /readyz` | Backend/discovery readiness; 503 when unavailable |

OpenAI uses `/v1` in the SDK base URL; Anthropic and TypeSafe use the server root.
Every inference endpoint returns `x-request-id` and `request-id` headers.
The fake makes no upstream calls. Livepeer mode dispatches paid jobs through Builder Core.

### Anthropic versions

From version 2, Anthropic's SDK sends its key as `Authorization: Bearer` and asks for API version
`2026-10-21`. The gateway takes both that and the older `x-api-key` with `2023-06-01`, in any combination.
A request with both kinds of key is judged by `x-api-key`.

- **Sampling settings still work.** Anthropic removed `temperature`, `top_p` and `top_k` in `2026-10-21`. The
  gateway takes them in either version, because open models use them. SDK 2 sends them through
  `extra_body={"temperature": 0.2}`.
- **Native routes pass the version on.** No runner has been tested with `2026-10-21` on the network yet.

## Supported inputs

Both accept a nonempty model name and message list, `stream`, tool definitions,
tool choice, and temperature. OpenAI permits system/developer/user/assistant/tool
roles; Anthropic uses user/assistant roles and a top-level `system` value.
Text can be a string or a list of text blocks; extended media and reasoning shapes are described below. Tool history includes assistant calls
and client-supplied results referencing their IDs. IDs must be unique within history;
each result must refer to an outstanding call. All calls need results before another
generation. This scaffold validates references, not every provider-specific history rule.

| Feature | OpenAI | Anthropic |
| --- | --- | --- |
| Output limit | `max_tokens` or `max_completion_tokens`, defaults to 1024 | Required positive `max_tokens` |
| Tool definition | `type: function`, name, description, parameters | name, description, input_schema |
| Selection | `auto`, `none`, `required`, named function | `auto`, `none`, `any`, named tool |
| Tool input | JSON object encoded in `arguments` | Object in `input` |
| Tool result | `role: tool`, `tool_call_id`, text | `tool_result` block, text, optional `is_error` |
| Stream usage | `stream_options.include_usage` | Final message usage |
| Multiple completions | Only `n: 1` | One message |

Function definitions accept optional `strict:true` on OpenAI interfaces. The gateway validates
and enforces the supported parameter schema subset for those tools; omitted/false keeps existing
non-strict behavior. All generated arguments must encode JSON objects. Structured text and tool
schemas are independent and may be supplied together. See the
[Models/Responses contract](models-and-responses.md) for strict schema and streaming semantics.
The fake generates schema examples for strict tools and otherwise emits `{}` unless argument
fixtures are supplied. Anthropic tool definitions retain their existing non-strict behavior.
Nullable SDK fields `caller` and `toolset_name` are accepted on historical Anthropic
tool-use blocks only when null; their non-null features are unsupported.

Unknown fields, unsupported content types, malformed JSON, and invalid supported
fields return HTTP 400 with a protocol-specific error envelope. Unsupported fields
are never silently dropped, except [`store`](sdk-alterations.md#storage). Optional fields generally should be omitted rather than
sent as null unless the request model explicitly allows null.

## Output and streaming

Nonstream responses contain provider-shaped assistant messages, finish reasons, and
usage. OpenAI streams completion chunks with content or indexed tool-call deltas,
a finish chunk, optional usage chunk, then `[DONE]`. Anthropic streams message start,
content block start/delta/stop, message delta, and message stop events. Tool JSON may
span several fragments. Backends may emit sequential text and multiple tool blocks;
the fake selects one tool unless parallel calls are explicitly enabled.

Before the stream starts, a failure returns the status its cause maps to: 400, 409, 502, 503 or 504
([table](#livepeer-backend)). A balance that is too low is a [429 or 402](#when-a-prepaid-balance-is-too-low). Generation deadline expiry before response commit returns 504. After headers commit, failures emit an error frame and close
without a success terminator. OpenAI midstream error framing is a gateway convention,
not a claim of universal provider behavior. Cancellation closes the backend generator.
The gateway never automatically retries a failed or partial generation.

## Fake semantics

- Any model name uses the same fake backend.
- Plain text yields `Echo: <latest message text>` in four-character fragments.
- Offered tools trigger the first tool, or the explicitly selected tool; `none` disables this.
- A latest message with tool results yields `Tool result: <result text>` in auto mode.
- Required or named choice can request another tool even after results.
- Call IDs are deterministic and advance with the number of historical calls.
- Input usage is zero; output usage counts characters. It is not token or billing data.
- Text limits count characters and yield `length`/`max_tokens` when truncated.
- Tool arguments are not truncated; temperature and descriptions do not influence fake
  generation, and schemas do so only for strict tools and structured output. They remain available
  to replacement backends.

## Extended generation and deferred endpoints

Reasoning, sampling controls, structured output, citations, hosted search, interleaved client
tools, and image/audio contracts are implemented in the gateway and deterministic fake.
See the [extended generation contract](extended-generation.md) for exact fields, limits,
examples and gateway extensions. Livepeer routes can opt into structured output, reasoning on/off,
stop controls and parallel tools, and into image input, which has passed paid checks on a vLLM route.
Guarded sampling, reasoning effort/budget and audio input controls remain unverified live. Requests and history a route has not enabled still fail before
paid dispatch.

See [Models and Responses](models-and-responses.md) for their separate stateless contract.
Embeddings, stored conversations, and card payments remain outside this slice. Registry mode provides prepaid balances and persistent usage and retail/wholesale accounting. The server's generated OpenAPI page lists routes but does not yet describe the
manually parsed request bodies; this document and request models define the contract.

## When a prepaid balance is too low

A [prepaid](../design-docs/accounting.md#prepaid-balances) customer is refused before any runner is chosen, with
the error OpenAI or Anthropic would send. TypeSafe documents none for this; 402 is one its SDK doesn't retry. Every answer carries `x-should-retry: false`.

| Endpoint | Status | Error |
| --- | --- | --- |
| Chat Completions, Responses | 429 | type `insufficient_quota`, code `credit_balance_exhausted` |
| Realtime, before it opens | 429 | the same |
| Realtime, while open | Close code 1008 | the same, in an `error` event |
| Messages | 402 | type `billing_error` |
| System One | 402 | type `billing_error` |

## Livepeer backend

Without a catalog or `GATEWAY_MODEL_ROUTES`, Livepeer mode serves one pass-through route, `qwen3.8-27b`. Pass-through
routes follow the [native contract](native-inference.md), not this page's. A `validated` route
preserves the interfaces above but uses real runner output and usage. It supports one
choice and a runner that streams OpenAI chat chunks with usage and `[DONE]`. Explicit parallel
requests on enabled routes stream independently indexed calls; other requests preserve sequential
normalization. Missing usage, malformed/truncated output, unsupported finish reasons, unenabled
reasoning content, or text after tools fail explicitly. No token counts are fabricated.

Before headers, an operation conflict maps to 409. A failed job is answered from Builder Core's
`recovery`, what the engine says is safe to do next. The table covers the failures the gateway answers itself, on
both kinds of route. On a pass-through route a runner's own error is forwarded with its status and body instead:

| Engine `recovery` | Status | OpenAI type | Anthropic type |
| --- | --- | --- | --- |
| `retry`: nothing ran and nothing was paid | 503 | `api_error` | `api_error` |
| `admin`: the operator must act first, such as by adding funds; nothing was paid | 503 | `api_error` | `api_error` |
| `admin`: otherwise, after a paid attempt | 502 | `api_error` | `api_error` |
| `check`: it may have run or been charged | 504 for a timeout, else 502 | `timeout_error` or `api_error` | the same |
| `fix_request`: the runner refused the request with its own 4xx | 400 | `invalid_request_error` | `invalid_request_error` |
| `final`: it ran and failed, or was given up | 502 | `api_error` | `api_error` |

Only a 503 written by the gateway says that nothing ran; a runner's forwarded 503 may follow a paid attempt. A `check` job is never a 503, and its 502 has the same body as a
`final` one: the response does not yet say which of the two it is. A spent allowance is the operator's, so it is an
`admin` failure and never a 429; `livepeer_allowance_exhausted` in the log names it. A 429 from the gateway is about
the customer: [their balance](#when-a-prepaid-balance-is-too-low), or their realtime sessions. Public errors omit upstream details. See the [Livepeer contract](../design-docs/livepeer.md)
for cancellation, tool-result translation, request correlation, and engine-owned accounting.

See [accounting and reporting](../design-docs/accounting.md) for API-key permissions,
provider-shaped reporting endpoints and their supported subsets.

## Native forwarding status

Native forwarding is the default route mode. Validated routes
retain the compatibility guarantees above. In native mode the backend owns tools, schemas
and generation controls; the gateway owns auth, admission, transport and usage accounting.
See the [native contract](native-inference.md) for configuration, constraints and remaining live
acceptance, and the [System One contract](system-one.md) for decision models. Dependencies pin Builder
Core `v0.5.0`, which takes the Python SDK from PyPI. Compose runs the images that `livepeer/`
publishes of Node and Clearinghouse Batteries, pinned by digest.
