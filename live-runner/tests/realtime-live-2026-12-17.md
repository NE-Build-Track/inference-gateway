# Realtime sessions on the live network

On 17 December 2026 `/v1/realtime` held paid voice sessions on `live/voice-agent` at `ai1.eliteencoder.net`, through the
Compose stack in `deploy/livepeer/gateway` with all four images built from the branch that adds it. Models and
prices came from a catalog file, the voice agent at $0.08 a minute.

`scripts/test-live-realtime.py` covers connecting, a session update, text to speech, a tool call and its result, turn
detection, transcription of a recording, a spoken answer to it, and an unknown event.

| Client | Passed |
| --- | --- |
| `openai` 3.52.0, current dialect | 9 of 9, on the second run |
| `openai` 3.52.0, beta client | 9 of 9 |
| `openai` 1.76.0 | 9 of 9 |

| Other check | Result |
| --- | --- |
| Opening a session | 0.7 to 0.9 seconds, with the runner reserved and set up |
| A second session for the same customer | 429 |
| Another customer while the one slot is taken | 503 with `Retry-After: 30`, and no charge |
| A session held for 150 seconds | Paid for throughout, charged $0.20 for 150 seconds |
| Chat, Responses and Messages on Qwen from the same catalog | 14 of 14 |

**The first session was lost after 10 seconds.** The signer couldn't read the payer's funds from the chain at the first
renewal and answered `payer funds unavailable`. Builder Core took that as final and stopped paying. The gateway
closed the socket with 1011 `session_lost` and charged 10 seconds. It didn't happen again in five more sessions. The
gateway can't prevent it: a passing failure to read the chain should be tried again, in the signer or Builder Core.

## Cost

Six sessions, 248 seconds, brought in $0.3307 and cost $0.0000001: the runner's price is $0.000001 an hour and looks
like a test price. With the chat requests the total was $0.0018, and the gateway's report equalled what Batteries
took.

## Not covered

More than one runner, the `direct` style on a live runner, many sessions at once, an hour-long session, and Railway.
