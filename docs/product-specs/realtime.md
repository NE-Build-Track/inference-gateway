# Realtime sessions

`/v1/realtime` holds a live voice or text conversation over a WebSocket, with OpenAI's own SDK, on any network runner
that speaks OpenAI's Realtime protocol. [What OpenAI offers](../references/openai-realtime.md) is listed option by
option, with what today's runner supports.

```python
client = AsyncOpenAI(base_url="https://your-gateway/v1", api_key=gateway_key)
async with client.realtime.connect(model="voice-agent") as connection:
    await connection.session.update(session={"type": "realtime", "instructions": "Be brief."})
    async for event in connection:
        ...
```

The current SDK client and the older `client.beta.realtime` both work. The beta client connects with `wss` whatever
`base_url` says, so a gateway without TLS needs `websocket_base_url="ws://…/v1"`.

It is WebSocket only, for a server. **Don't put a gateway key in a browser**: let the browser talk to your own server.
Client secrets, WebRTC, phone calls, transcription sessions and translation are [not offered yet](../exec-plans/completed/realtime.md#phases).

## What the gateway does with the messages

It relays every frame as it is, both ways and in order, so options and events it has never heard of reach the runner.
There are two exceptions:

- It reads the tokens on the runner's `response.done`, and forwards the event unchanged.
- It holds back a `session.update` or `response.create` that carries an **MCP tool**, and answers with an `error` event
  whose code is `mcp_not_allowed`. The session goes on. An MCP tool holds an address and often the customer's
  credential for it, and an independent operator's runner would use them. A route's `allow_mcp` lets them through.

The client's key and headers never reach the runner. The gateway stores and logs nothing that was said. It can't
promise that for the runner: approve only orchestrators you trust.

## When a session doesn't start

The runner is reserved before the socket opens, so a failure is an HTTP status with a reason.

| Status | Why |
| --- | --- |
| 400 | No model, a model that isn't realtime or has no price, a dialect its runner doesn't speak, `intent` or `call_id`, or the runner refused the reservation with a 4xx |
| 401, 403 | A bad key, or one without `inference` |
| 429 `credit_balance_exhausted` | The customer's [prepaid balance](../design-docs/accounting.md#prepaid-balances) can't cover one minute |
| 429 `rate_limit_exceeded` | The customer has as many sessions open as they may |
| 502 | The runner refused or failed, or went silent for 10 seconds after it was reserved |
| 503 with `Retry-After` | Every runner is busy or away, the gateway is at its limit, or its own allowance is spent |
| 504 | The runner didn't answer the reservation in time. The network may have been paid |

## How a session ends

| Close code | Why |
| --- | --- |
| The runner's own, or 1000 | The runner hung up |
| 1008 `session_expired` | The longest time is up |
| 1008 `credit_balance_exhausted` | The customer's prepaid balance can't cover the next minute. An `error` event with the same code comes first |
| 1011 `balance_unavailable` | The gateway couldn't check a prepaid balance before the time already held for ran out |
| 1011 `session_lost` | The runner, or the network's payment for it, went away, or the runner took no message for 10 seconds |
| 1012 | The gateway is stopping |

## What it costs

A customer pays `per_minute` for the time the socket is open, in whole seconds rounded up, silence included: the
runner is held for them. The price is the one in force when the session starts.

- A session that never opened costs nothing.
- A session that expired, was lost or met a stop is charged for the time it was open.
- **A session cut off by a crash of the gateway is free**, because its end was never recorded. The network's cost is
  still in the wholesale report.
- Tokens are recorded when the runner reports them, and don't change the charge. A count above a billion is ignored.

`GET /admin/usage`, on the [private port](admin-api.md), reports `session_seconds`, apart from the `audio_seconds` of [recordings](transcription.md).

## Configure a realtime model

Add it to the [catalog](catalog.md), or to `GATEWAY_MODEL_ROUTES`, with `"mode": "realtime"`. A new runner needs an entry and
no code, as long as it connects in one of these two styles:

| Setting in `realtime` | Meaning | Default |
| --- | --- | --- |
| `connect.style` | `direct` opens the socket at `path`. `client_secret` first asks the runner for a secret that works once | `direct` |
| `connect.path` | The runner's WebSocket path | `/v1/realtime` |
| `connect.dialects` | For `direct`: what the runner speaks, of `current` and `beta`. It is told by the `OpenAI-Beta` header | `["current"]` |
| `connect.secret_paths` | For `client_secret`: where to ask, for each dialect it speaks | |
| `max_session_seconds` | The longest session; 3600 is OpenAI's own limit, and 86370 the most. Builder Core's `LPB_SESSION_MAX_DURATION_S` must be at least 30 more, or the gateway doesn't start | 3600 |
| `keepalive_path` | A path the engine may ask while nothing is open through it | None |
| `allow_mcp` | Pass MCP tools on | `false` |

| Gateway setting | Meaning | Default |
| --- | --- | --- |
| `GATEWAY_REALTIME_SESSIONS_PER_USER` | Sessions one customer may hold at once | 1 |
| `GATEWAY_REALTIME_MAX_SESSIONS` | Sessions the gateway holds at once | 16 |

The gateway enforces both. A runner can't: every session looks to it like the gateway's. With one shared
`GATEWAY_API_KEY` the gateway can't tell customers apart either, and only the second applies. It raises Builder
Core's `LPB_MAX_SESSIONS` and `LPB_MAX_SESSIONS_PER_ACTOR` to the second when they are lower.

A runner serves the route when it registers the app in `persistent` mode on an approved orchestrator and has a free
slot. Its metadata isn't read. A model can be sold from several apps, one entry for each: a session uses the first
that speaks the client's dialect and has a free runner, with that entry's limits. While one is free, the model is in the OpenAI model list.

A proxy in front of the gateway must pass WebSocket upgrades and allow connections as long as the longest session.

## Limits to know

- **On 17 December 2026 one runner on the network offered realtime**, `live/voice-agent` on `ai1`, for one session at
  a time.
- A frame holds at most 16 MiB; OpenAI allows 15 MiB of audio in one event.
- A deploy ends every open session.
- **A runner can look busy for about 30 seconds after a session ends.** The gateway picks from a list that is read every
  30 seconds, so a customer can get a 503 for a slot that is already free. Nothing is paid or charged.
- If the signer can't read the payer's funds at a renewal, the network stops paying and the session is lost. That
  happened once in the [live run](../../live-runner/tests/realtime-live-2026-12-17.md).
