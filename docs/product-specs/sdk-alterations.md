# How the gateway changes SDK requests

On a pass-through route, the default, the gateway forwards an OpenAI or Anthropic SDK's message to the
runner as it was sent. The runner, not the gateway, must support that SDK's format.

This page lists every exception. Each is a deliberate choice: the gateway behaves differently from
the provider's own service here. Two have a flag for an operator who wants the original behavior.

## What changes

| The client sends | The runner receives | The client gets back | Flag |
| --- | --- | --- | --- |
| A streamed chat completion, `include_usage` missing, `null` or `false` | `stream_options.include_usage: true` | The stream without token usage | `GATEWAY_ADD_STREAM_USAGE` |
| A streamed chat completion with `include_usage: true` | Unchanged | Unchanged, with token usage | |
| A Responses request, `store` missing, `null` or `true` | `store: false` | Unchanged; the answer may say `store: false` | `GATEWAY_FORCE_STORE_FALSE` |
| A chat completion with `store: true` | `store: false` | Unchanged | `GATEWAY_FORCE_STORE_FALSE` |
| Anthropic Messages | Unchanged | Unchanged | |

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
  conversation, and there is none. Ignoring them would answer without the conversation. The client
  must send the whole conversation in `input`.
- **`background: true`** on a Responses request, which needs the response stored until it is fetched.

The [native contract](native-inference.md#routing-and-forwarding) lists the other requests a
pass-through route refuses, such as ambiguous JSON.

## The flags

Both default to `true`, which is the behavior above. Set one to `false` to turn it off. They apply to
the whole gateway and need a restart.

| Setting | With `false` |
| --- | --- |
| `GATEWAY_ADD_STREAM_USAGE` | The gateway doesn't ask for usage. With customer billing on (`GATEWAY_ACCOUNTING_DB`), a streamed chat completion that doesn't ask for usage is refused with HTTP 400, because it couldn't be charged. With billing off, it passes unchanged, and no token counts are recorded |
| `GATEWAY_FORCE_STORE_FALSE` | The client's `store` reaches the runner as sent, so a runner may store the conversation. The requests above are still refused, because the next request may go to another runner |

## Known gap: a client that disconnects early isn't charged

A runner normally reports a stream's token usage at its end. If the client disconnects before then, the
gateway has no token count and charges the customer nothing. The network still charges the operator for
the job. This applies to all three APIs.

There is no setting for it. Compare `disconnected` requests with their wholesale cost in the
[accounting reports](../design-docs/accounting.md) to see whether it matters for your traffic. Some
runners can report running totals on every chunk (vLLM's `continuous_usage_stats`); the gateway records
the last total it sees, but doesn't ask for them.

## Translated routes

A route with `"mode":"validated"` doesn't forward the message. The gateway reads it and writes an OpenAI
request of its own, so a runner that speaks only OpenAI chat can serve every SDK. The gateway must
know each field, and refuses a request with one it doesn't ([compatibility](compatibility.md)).

Storage and usage look the same to the client there: nothing is stored, the requests above are refused,
and usage is shown only when asked for. With `GATEWAY_FORCE_STORE_FALSE=false`, a translated route
refuses `store: true`, because it can't honor it.
