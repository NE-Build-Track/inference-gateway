# Realtime sessions

Status: **phase 1 is built and [ran live](../../../live-runner/tests/realtime-live-2026-12-17.md) on 17 December 2026.** Phases 2 to 4
are not started. The contracts are [realtime sessions](../../product-specs/realtime.md) and [the catalog](../../product-specs/catalog.md);
where they and this plan differ, they are right.

Let a client hold a live voice conversation through the gateway with OpenAI's own SDK, on any network runner that
speaks OpenAI's Realtime protocol. The gateway authenticates, reserves a runner, relays the events as they are, and
charges by the minute.

What OpenAI offers, option by option, with what today's runner supports and the phase that brings it, is in
[OpenAI Realtime: features and options](../../references/openai-realtime.md).

## Decided by the owner

On 17 December 2026:

- WebSocket only at first. Browser apps go through their own server.
- Price by the minute at first.
- Not specific to one runner. Any live runner that speaks the protocol can serve a route, with a price for each app.
- One catalog file for models and prices, read at startup.
- MCP tools are blocked unless a route allows them.
- One session for each customer by default.
- A session cut off by a gateway crash is free. [The alternatives](#charging) stay open.

## What is proven

A throwaway relay on Builder Core's sessions ran against `live/voice-agent` on `ai1`, the only realtime runner on
the network, on 17 December 2026. Three clients each passed all 10 cases: `openai` 3.52.0 in the current dialect,
its beta client, and `openai` 1.76.0. The cases were connect, session update, text to speech, speech to text,
server turn detection, a spoken answer to speech, a tool call, its result, token usage, and an error for an unknown
event. A call opened in 0.33 to 0.45 seconds. The relay changed no event.

It also showed what the design must handle:

- The runner fixes a call's dialect by **how it is set up**, not by what the client then sends.
- The runner has one slot. A second caller's socket was accepted and then closed with no reason.
- The runner reports text tokens on `response.done`, without saying how much was audio.

## Phases

| Phase | What | Starts when |
| --- | --- | --- |
| **1** | Conversations over WebSocket, both dialects, per-minute prices, limits, the catalog file | This plan is approved |
| **2** | Client secrets, so a browser connects without the customer's key | A browser app needs it |
| **3** | Transcription sessions; prices by audio token | A runner offers transcription, or reports audio tokens |
| **4** | WebRTC; translation sessions | A runner and a customer need it, and [its billing](#phase-4-webrtc) is solved |

GPT-Live is a different protocol and phone calls need a SIP trunk: neither is planned.

## Configuration

### Today

Routes are a JSON array in an environment variable, `GATEWAY_MODEL_ROUTES`, read at startup. Prices are not
configuration: `gateway prices set` writes each one to the accounting database as a version that can never change,
so an old charge can always be explained. An operator keeps the two in step by hand.

### Proposed: one catalog file

`GATEWAY_CATALOG_FILE` names a JSON file that lists every model the gateway sells, with its app, how to reach it and
what it costs. The gateway reads it **once, at startup**. A change needs a restart, as it does for routes today.

```json
{
  "models": [
    {
      "name": "qwen3.8-27b",
      "app": "blueclaw/chat/qwen3.8-27b",
      "price": {
        "version": "qwen-2026-12",
        "currency": "usd",
        "input_per_million": "0.50",
        "cached_input_per_million": "0.10",
        "output_per_million": "3.00"
      }
    },
    {
      "name": "voice-agent",
      "app": "live/voice-agent",
      "mode": "realtime",
      "realtime": {
        "connect": {
          "style": "client_secret",
          "path": "/realtime",
          "secret_paths": {"current": "/realtime/client_secrets", "beta": "/session"}
        },
        "max_session_seconds": 3600,
        "keepalive_path": "/healthz"
      },
      "price": {"version": "voice-2026-12", "currency": "usd", "per_minute": "0.08"}
    }
  ]
}
```

The prices are examples.

| Setting in `realtime` | Meaning | Default |
| --- | --- | --- |
| `connect.style` | `direct`: open the socket at `path`. `client_secret`: first ask the runner for a one-time secret | `direct` |
| `connect.path` | The runner's WebSocket path | `/v1/realtime` |
| `connect.secret_paths` | For `client_secret`: where each dialect asks. A dialect left out is not served | |
| `connect.dialects` | For `direct`: the dialects the runner takes | `["current"]` |
| `max_session_seconds` | The longest session | 3600, OpenAI's limit |
| `keepalive_path` | A path the engine may ask while nothing is open through it | None |
| `allow_mcp` | Let a client give the runner [MCP tools](#what-the-gateway-reads) | `false` |

Rules:

- **The file is the source of truth for the models in it.** At startup the gateway stores each price in the
  accounting database as an unchangeable version and makes it the active one. To change a price, give it a new
  `version`. The same version with other numbers stops the gateway from starting.
- `GATEWAY_MODEL_ROUTES` and `gateway prices set` keep working without a file. With one, `GATEWAY_MODEL_ROUTES` must be
  unset, and `prices set` refuses a model the file prices, so two places can't disagree.
- `price` may be left out with customer billing off, or when `gateway prices set` gave the model one. Otherwise the
  gateway doesn't start.
- The file holds no secrets, so it can be reviewed and kept in version control. Keys and payment settings stay in
  the environment.
- Unknown settings stop the gateway from starting, so a misspelling can't be ignored.

A restart ends open sessions. Reloading without one is left out until an operator needs it: a half-applied
price list is harder to reason about than a restart.

**Why connection details are configuration.** Discovery doesn't say them in a format the gateway can rely on: `ai1`'s
record is its own, and the live runner standard is [out](../../design-docs/decisions.md#the-live-runner-standard-removed).
A new runner that speaks the protocol needs a catalog entry and no code, unless it connects in a third style.

### Gateway-wide settings

| Setting | Meaning | Default |
| --- | --- | --- |
| `GATEWAY_CATALOG_FILE` | The catalog | Unset |
| `GATEWAY_REALTIME_SESSIONS_PER_USER` | Sessions one customer may hold at once. Applies with issued keys | 1 |
| `GATEWAY_REALTIME_MAX_SESSIONS` | Sessions the whole gateway holds at once | 16 |

**Builder Core's own limits must rise with these.** The gateway runs every job as one engine actor, and
`LPB_MAX_SESSIONS_PER_ACTOR` defaults to 2, so the third customer would be refused. The gateway raises it, and
`LPB_MAX_SESSIONS`, to its own total when they are lower.

## Phase 1

### One session, step by step

1. The client opens `GET /v1/realtime?model=voice-agent` with its gateway key as a Bearer token.
2. The gateway reads the dialect: `OpenAI-Beta: realtime=v1` is the beta, anything else is current.
3. It checks the key and its `inference` scope, the model, the dialect, the price and the limits.
4. It opens an engine session on the route's app, with the request ID as `operation_ref`.
5. It connects to the runner in the route's style.
6. **Only then does it accept the client's socket.** Until here a failure is an ordinary HTTP error with OpenAI's error
   body, which an SDK shows as such, instead of a socket that opens and closes.
7. It relays frames both ways, in order, unchanged.
8. When either side closes, or time runs out, it closes both and the engine session, then records the time and the charge.

Nothing may be lost between steps 4 and 8: whatever fails, the engine session is closed, because an open one
keeps paying.

| Before the socket opens | Status |
| --- | --- |
| No key, or a bad one | 401 |
| The key lacks `inference` | 403 |
| Unknown model, not a realtime model, a dialect the route doesn't serve, `intent` or `call_id` | 400 |
| The customer is at their limit | 429 |
| The gateway is at its limit, or every runner is busy | 503 with `Retry-After` |
| The gateway's allowance is spent | 429 `insufficient_quota`, as for other routes |
| The runner refused or failed the setup | 502 |

| After it opens | Close code |
| --- | --- |
| The client or the runner hung up | Theirs, or 1000 |
| The session reached its longest time | 1008, reason `session_expired` |
| The gateway is stopping | 1012 |
| The network stopped funding the session, or the runner was lost | 1011 |

### What the gateway reads

The relay is a pass-through like the [native routes](../../product-specs/native-inference.md), with two exceptions, to
be documented with the other [alterations](../../product-specs/sdk-alterations.md):

- **`response.done` from the runner**, for its token counts. It is forwarded unchanged. Other frames are not parsed:
  most are audio.
- **MCP tools from the client.** An MCP tool holds an address and often the customer's credential for it, and the
  runner, an independent operator, would use them. Unless the route sets `allow_mcp`, a `session.update` or
  `response.create` that holds an MCP tool isn't forwarded, and the client gets an `error` event that says why. The
  session goes on.

The client's key, cookies and other headers never reach the runner. `OpenAI-Safety-Identifier` is dropped too.

Nothing said is stored or logged by the gateway. As with `store: false`, that is no promise about the runner.

### Charging

- The charge is the time from the moment the client's socket is accepted until it closes, in whole seconds rounded up,
  at `per_minute / 60`. Silence counts: the runner is held.
- A session that never opened costs nothing.
- The price is fixed when the session starts.
- **A session cut off by a gateway crash isn't charged**, as ChatLPT does for voice. The network's cost is still in the
  wholesale report. A stop in the usual way records and charges each session. Two alternatives:
  - *Save the time used every 30 seconds, and charge up to the last save at the next start.* At most 30 seconds are
    lost. It costs one small write for each session every 30 seconds. Worth adding if crashes or long calls make the loss
    matter.
  - *Charge from the network's record of the job.* It says what was paid for, not how long the customer was
    connected, and it arrives late. Not recommended.
- Token counts are added up and stored for information. They don't change the charge.

The accounting database moves to schema 5: a price gets a unit (`token` or `minute`) and a per-minute rate, and a request
gets its seconds. The triggers that make a price unchangeable cover the new columns. Earlier gateways refuse a
version 5 database, so the upgrade notes ask for a backup.

Reports: `/v1/gateway/usage` adds seconds. Both cost reports include the charges. OpenAI's token report shows the
tokens, when there are any.

### Limits

- The session's longest time, the customer's sessions and the gateway's sessions, as above. **The gateway enforces
  them.** A runner can't: it sees one payer, the gateway, and only limits how many sessions it holds in all.
- With one shared `GATEWAY_API_KEY` the gateway can't tell callers apart either, so only its total applies.
- A frame holds at most 16 MiB, which fits OpenAI's 15 MiB audio event. Each direction waits for the other side to take
  a frame before reading the next, so a slow client can't fill the gateway's memory.
- A socket that stops answering pings is closed.
- A client that says nothing is held to the longest time, and pays for it.

### Choosing a runner

A realtime route takes a runner with its app, in `persistent` mode, with a free slot, on an approved orchestrator. Its
metadata isn't read: the route says what it needs. The engine's selection applies the same rule, in a branch of its
own for session jobs, which carry no model and no path.

If a runner is busy the engine may try another that offers the app. A session that has opened is never moved: the
conversation lives on its runner.

### Model list

OpenAI lists its realtime models beside the others, and one SDK uses both. So a realtime model with a free runner joins
the OpenAI list, and never the Anthropic or TypeSafe ones. Calling it on a chat endpoint is a 400.

### Where it goes in the code

| Part | Work |
| --- | --- |
| `core/realtime.py` | The port: open, send, receive, close, and how it ended |
| `backends/realtime_livepeer.py` | The engine session and the two connection styles |
| `adapters/realtime_socket.py` | The client's socket, the relay, limits and closing |
| `catalog.py` | The file: read, check, and store its prices |
| `core/accounting.py`, `adapters/ledger.py`, `adapters/reports.py`, `cli.py` | Minute prices, schema 5, reports, `prices set --per-minute` |
| `backends/discovery.py` | The selection branch for sessions |
| `app.py`, `runtime.py`, `config.py` | The route, startup checks, settings |
| `testing.py` | A fake realtime runner, so the quick start and the tests need no network |
| `pyproject.toml` | `websockets`, which Uvicorn needs to serve a socket. It isn't installed today |

On a stop, sockets close first, then the engine's sessions (10 seconds at most). The sums in `compose.yaml` and
[operations](../../OPERATIONS.md) are worked out again.

## Work

Each step ends with `make check` passing.

- [x] 1. The catalog file for today's routes and prices. Useful without realtime, so it can be merged alone.
- [x] 2. Minute prices, schema 5 and reports.
- [x] 3. The port, the fake runner and the socket, with the SDK tests on the fake.
- [x] 4. The Livepeer backend, both connection styles, selection and the engine's limits.
- [x] 5. Documentation: a product spec, alterations, accounting, operations with upgrade notes, and Compose.
- [x] 6. A live run on the network, recorded in `live-runner/tests`.

## Acceptance

- `openai` in the current dialect, its beta client and 1.76.0 pass the 10 cases through the gateway, on the fake and
  live. Both connection styles pass on the fake.
- Frames arrive byte for byte and in order, text and binary, both ways, apart from a refused MCP event.
- Every row of the two failure tables is tested, and after each one the engine holds no open session.
- A second session for one customer is a 429, and a busy runner a 503, before the socket opens.
- A client that vanishes, a runner that vanishes, the longest time, and a stop each close both sides and charge the
  right seconds. A kill charges nothing and leaves the request `interrupted`.
- A catalog with a reused version and another price, an unknown setting, or a missing price with billing on stops the
  gateway with a message that names the model.
- A version 4 database upgrades with its charges unchanged.
- The live run's charge matches its seconds, and its wholesale cost matches Batteries.

## Phase 2: client secrets

A browser can't be given the customer's key. `POST /v1/realtime/client_secrets`, and `/v1/realtime/sessions` for the beta,
would return a gateway secret that opens one session before it expires, 10 seconds to 2 hours from now. It is the
gateway's own: the runner's secret is never shown. The browser sends it as the subprotocol
`openai-insecure-api-key.<secret>` or as a Bearer token. The session settings sent with the request are kept and applied
when it connects. Secrets are stored as hashes, as keys are. Browsers also need an allowed-origins setting.

## Phase 3: transcription, and prices by audio token

`intent=transcription` opens the same socket for a route that says it serves transcription. A minute price fits it as it
is. Prices by audio token need a runner that reports audio and text apart, which `ai1` doesn't. The price would gain
audio rates, as OpenAI's does, and a session would be charged from the counts on each `response.done`.

## Phase 4: WebRTC

`POST /v1/realtime/calls` would pass the browser's offer to the runner and its answer back. `ai1`'s runner accepts this
today. **The audio then goes straight between the browser and the runner, not through the gateway.** So:

- The gateway doesn't see when the call ends. It needs the runner to say so, or a control connection of its own, or
  it must charge for the whole reservation.
- The browser and the runner learn each other's network addresses.
- The runner must be reachable for UDP, or a TURN relay is needed.

Settle the first before starting. Translation has its own address and events, and needs a runner that offers it.

## Risks

- **One runner, one slot.** One call blocks every other customer. Don't sell this until more runners offer it.
- **Its price looks like a test price:** $0.000001 an hour. The catalog's price must not be set from it.
- **The minute price can lose money** on a runner that charges more per second than a customer pays. The wholesale
  report shows it; nothing prevents it.
- **OpenAI's protocol changes.** A relay that doesn't read events mostly doesn't notice, but an SDK update can need a
  runner update.
- **One process holds the sessions.** A deploy ends every conversation.
