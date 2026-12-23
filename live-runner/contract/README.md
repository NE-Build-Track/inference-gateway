# Runner contract version 1: candidate deployment

[deployment.schema.json](deployment.schema.json) describes operator input;
[metadata.schema.json](metadata.schema.json) describes the compact advertisement.
Both are generated from the shared [Python contract](../../src/inference_gateway/adapters/runner_metadata.py).
Tests fail if the checked-in schemas or [profiles](profiles.json) drift from that code.

The Python validator additionally checks endpoint/profile coherence, metadata byte size,
model revision type, duplicate endpoints, and HTTP origin semantics. JSON Schema alone
is not the full admission validator. Version 1 currently permits only `candidate`
admission. The gateway selects by what the metadata declares, on orchestrators its operator
approved; production certification remains external to this metadata.

Model identity is exact and separate from app identity. No app fallback or automatic
alias rewrite is permitted. One deployment advertises one model. All endpoints on that
registration share the orchestrator's capacity limit. Multiple registrations against
one physical engine require a shared capacity pool or explicit conservative partition;
this renderer does not create them.

## Fixed profile meanings

| Operation | Path | Accounting observer requirement |
| --- | --- | --- |
| `chat_completions` | `/v1/chat/completions` | Prompt/completion usage; cached input subset; a stream reports usage only when `stream_options.include_usage` asks for it |
| `responses` | `/v1/responses` | Input/output/cache usage from terminal response events; stateless profile only |
| `messages` | `/v1/messages` | Combine message-start/message-delta usage by protocol semantics, without double counting |
| `systemone` | `/v1/systemone` | Input/output usage from the unary response; zero output is valid; no streaming |
| `speech` | `/v1/audio/speech` | None from the runner: the gateway counts the characters of `input`. The bundle has no runtime for it |
| `transcriptions`, `translations` | `/v1/audio/transcriptions`, `/v1/audio/translations` | `usage` of type `duration`, in seconds, in `json` and `verbose_json` answers. The bundle has no runtime for them |
| `image_generations`, `image_edits`, `image_variations` | `/v1/images/generations`, `/v1/images/edits`, `/v1/images/variations` | None from the runner: the gateway counts the images in `data`. The bundle has no runtime for them |
| `embeddings` | `/v1/embeddings` | `usage.prompt_tokens`. The bundle doesn't render it |
| `decisions`, `responses_compact` | `/v1/decisions`, `/v1/responses/compact` | `usage`, as in a response. The bundle doesn't render them |
| `completions` | `/v1/completions` | `usage`, as in a chat completion, also streamed. The bundle doesn't render it |
| `moderations` | `/v1/moderations` | None from the runner: the gateway counts the characters of `input`. The bundle doesn't render it |
| `responses_input_tokens`, `messages_count_tokens` | `/v1/responses/input_tokens`, `/v1/messages/count_tokens` | Not charged; the answer needs `input_tokens`. The bundle doesn't render them |

These profiles define test targets, not claims that a declared runtime passes. Native
requests retain backend validation semantics. Profiles do not promise every provider
extension or gateway-enforced strict schemas. Unknown operation IDs/profile mutations
are rejected; advertisements cannot supply arbitrary paths or executable usage extractors.

The gateway asks the runner for chat stream usage, and hides it from a client that didn't ask. With
`GATEWAY_ADD_STREAM_USAGE=false`, a gateway that bills refuses a stream that doesn't ask. No renderer changes
customer requests. Missing usage cannot become a fabricated zero or successful charge.

The Responses profile requires verified retention/background policy. Some backend
versions store responses by default; an endpoint declaration alone is insufficient.
Neither storage policy certification nor stateful job affinity/payment is implemented
in this candidate scaffold. Do not admit stored/background calls on this basis.

## Runner identity without a node patch

Bundles place `runner_id` in metadata using the same value as the node registration ID, because the
node doesn't report it in discovery. Builder Core's runners carry none of their own (its D63), and
the gateway neither fills one in nor selects by it: it names a deployment for its operator.

The 1,024-byte metadata bound includes the field; the renderer rejects oversized declarations rather
than truncating them.

Node PR #1 is not required: the bundle's node comes from the [image lock](../images.lock.json), from
unmodified source. The gateway must understand every profile a runner advertises, so `systemone` needs
v0.2.0 or later on SGLang and v0.2.1 or later on any other runtime.
