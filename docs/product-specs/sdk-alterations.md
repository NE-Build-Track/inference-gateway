# How the gateway changes SDK requests

On a pass-through route, the default, the gateway forwards an OpenAI or Anthropic SDK's message to the
runner as it was sent. The runner, not the gateway, must support that SDK's format.

This page lists every exception. Each is a deliberate choice: the gateway behaves differently from
the provider's own service here. Three have a flag for an operator who wants the original behavior.

## What changes

| The client sends | The runner receives | The client gets back | Flag |
| --- | --- | --- | --- |
| A streamed chat or [older](text-endpoints.md) completion, `include_usage` missing, `null` or `false` | `stream_options.include_usage: true` | The stream without token usage | `GATEWAY_ADD_STREAM_USAGE` |
| A streamed completion with `include_usage: true` | Unchanged | Unchanged, with token usage | |
| Any streamed completion, with billing on | `stream_options.continuous_usage_stats: true` as well | The same stream, [without the running totals](#a-client-that-leaves-early) | `GATEWAY_ADD_RUNNING_USAGE` |
| A Responses request, `store` missing, `null` or `true` | `store: false` | Unchanged; the answer may say `store: false` | `GATEWAY_FORCE_STORE_FALSE` |
| A chat completion with `store: true` | `store: false` | Unchanged | `GATEWAY_FORCE_STORE_FALSE` |
| Anthropic Messages | Unchanged | Unchanged | |
| [Speech](speech.md) | Unchanged | Unchanged | |
| A [transcription or translation](transcription.md#formats) as `text`, `srt` or `vtt` | `response_format: json` or `verbose_json` | The format it asked for, made by the gateway | |

Only the named field changes. Every other byte of the request stays as the client sent it, including
fields the gateway doesn't know. The gateway also never forwards the client's key; see
[headers and query](native-inference.md#routing-and-forwarding).

### Token usage on streamed chat completions

**Why:** customers are charged by tokens, and a runner reports a streamed chat's tokens only when asked.
OpenAI leaves them out by default, and so do most clients.

The gateway asks for usage and takes it out of the answer, so the client sees the stream it asked for:
the final chunk that holds only usage is removed, and so is a `usage` field on any other chunk.

### Storage

**Why:** OpenAI's Responses API stores each response unless the request says otherwise. Runners belong
to independent operators, and they shouldn't be asked to keep customers' conversations.

**What this doesn't do:** `store: false` asks the runner not to store. It can't prove that a runner
doesn't log or keep what it reads. Approve only orchestrators you trust with your customers' messages
(`GATEWAY_APPROVED_ORCHESTRATORS`).

### Realtime sessions

[Realtime](realtime.md) frames pass unchanged both ways, with one exception and no flag for the whole gateway: an event
that gives the runner an MCP tool is held back, and the client gets an `error` event that says so.

**Why:** an MCP tool often carries the customer's credential, and an independent operator's runner would use it. A
route's `allow_mcp` lets them through.

## What is refused

These get HTTP 400 before anything is paid, whatever the flags say:

- **`previous_response_id` and `conversation`** on a Responses request. They refer to a stored
  conversation, and there is none. Compacting and counting refuse them too. Ignoring them would answer without the conversation. The client
  must send the whole conversation in `input`.
- **`background: true`** on a Responses request, which needs the response stored until it is fetched.
- **`stream_format: "sse"`**, and text over 4,096 characters, on a [speech](speech.md#what-is-refused) request.
- **`stream: true`, or an upload over 8 MiB**, on a [transcription](transcription.md#what-is-refused) or a request for [images](images.md#what-is-refused).
- **A link to an image in a decision, an image to moderate, and `stream: true`** on the [endpoints that answer whole](text-endpoints.md#what-is-refused).

The [native contract](native-inference.md#routing-and-forwarding) lists the other requests a
pass-through route refuses, such as ambiguous JSON.

## The flags

All default to `true`, which is the behavior above. Set one to `false` to turn it off. They apply to
the whole gateway and need a restart.

| Setting | With `false` |
| --- | --- |
| `GATEWAY_ADD_STREAM_USAGE` | The gateway doesn't ask for usage. With customer billing on (`GATEWAY_ACCOUNTING_DB`), a streamed chat completion that doesn't ask for usage is refused with HTTP 400, because it couldn't be charged. With billing off, it passes unchanged, and no token counts are recorded |
| `GATEWAY_ADD_RUNNING_USAGE` | The gateway doesn't ask for running totals. A client that leaves a streamed chat early usually pays nothing |
| `GATEWAY_FORCE_STORE_FALSE` | The client's `store` reaches the runner as sent, so a runner may store the conversation. The requests above are still refused, because the next request may go to another runner |

## A client that leaves early

The network charges the operator for a stream even when the client disconnects before its end, so the customer is
charged for what the runner had reported by then:

| API | Charged after an early disconnect |
| --- | --- |
| Chat completions | The input, and the output tokens in the last running total the gateway read |
| Anthropic Messages, passed through | The input reported at the start, if the runner reports it there. Output is reported only at the end |
| Responses, passed through | Nothing: the runner reports usage only at the end |
| [Speech](speech.md#what-it-costs) | The whole text, once the audio starts |
| [Transcription and translation](transcription.md#what-it-costs) | Nothing: the runner reports the length at the end |
| Any API on a translated route whose runner speaks chat completions | As for chat completions |

With billing on, the gateway asks for running totals (`continuous_usage_stats`, which vLLM and SGLang read) on every
streamed chat and hides them. A client that asked for usage still gets the total at the end, and one that asks for
running totals itself gets them all.

- A client that hangs up after the answer's end marker, `[DONE]` for a chat, hasn't left early. The request is `succeeded`.
- A runner that ignores the field reports usage at the end, and an early disconnect there costs nothing.
- A runner that **refuses** it fails every streamed chat. Set `GATEWAY_ADD_RUNNING_USAGE=false`.
- The gateway can read a little ahead of the client, and charges for what it read:
  [usually up to about 20 tokens](../../live-runner/tests/early-disconnects-2026-12-23.md), more on a busy machine.
- A running total may leave out cached input. The customer then pays the full input rate for it.
- On a translated route the runner always streams, so leaving a request that doesn't stream is charged too. On a
  pass-through route it isn't.

## Translated routes

A route with `"mode":"validated"` doesn't forward the message. The gateway reads it and writes an OpenAI
request of its own, so a runner that speaks only OpenAI chat can serve every SDK. The gateway must
know each field, and refuses a request with one it doesn't ([compatibility](compatibility.md)).

Storage and usage look the same to the client there: nothing is stored, the requests above are refused,
and usage is shown only when asked for. With `GATEWAY_FORCE_STORE_FALSE=false`, a translated route
refuses `store: true`, because it can't honor it.
