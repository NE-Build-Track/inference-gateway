# Realtime with prepaid customers, on 22 December 2026

Paid voice sessions ran on `live/voice-agent` at `ai1.eliteencoder.net` through release A, for the first time with prepaid
balances. A balance that ran out ended the session as designed. The run found that a dropped connection was reported
as a normal ending, which this change fixes.

The stack is that of [the same day's paid suites](release-a-live-2026-12-22.md), with the voice agent at $0.08 a minute.
The recording was a sentence spoken by the voice agent itself.

## The SDKs

`scripts/test-live-realtime.py`: connecting, a session update, text to speech, a tool call and its result, turn detection,
transcription, a spoken answer, and an unknown event.

| Client | Passed |
| --- | --- |
| `openai` 3.52.0, current dialect | 9 of 9 |
| `openai` 3.52.0, beta client | 9 of 9, twice |
| `openai` 1.76.0 | 9 of 9 |

The runner was restarted during the run and then answered faster than before. The script missed answers that came before
its recording ended, and waited for another until it timed out. It now takes the first completed answer.

## Prepaid sessions

| Check | Result |
| --- | --- |
| Less than one minute's money | 429, before a runner was paid |
| An open session | Holds $0.08, one minute |
| $0.13 of credit | At 60 seconds an `error` event, `credit_balance_exhausted`, then close code 1008. Charged for 61 seconds, $0.0487 left |
| A second session for the same customer | 429 |
| Another customer while the one slot is taken | 503, and no charge |
| The gateway killed with SIGKILL after 12 seconds | `interrupted`, the hold came back, no charge. The next session opened |
| A silent session | Still open after 45 seconds |
| A session held for 150 seconds | Open throughout and charged exactly, at the second try |

## What it found

**A dropped connection looked like a normal ending.** Two sessions ended early, after 17 and 141 seconds, with 1000. The
gateway turned the engine's 1006, a connection that dropped without a close frame, into 1000. Whether these two
dropped isn't known, because the code wasn't logged. The runner left the network about a minute after the second and
came back at a new address. A drop is now 1011 `session_lost`, and the log has the runner's own code. The fix was
tested with a fake runner, and the engine's 1006 with real sockets; no session has dropped live since.

**A freed slot looks busy for about 30 seconds.** Requests in that time got a 503 from the gateway without reaching the
runner. It is in the [debt tracker](../../docs/exec-plans/tech-debt-tracker.md).

**The orchestrator failed twice** with 502 `payment challenge unavailable`, seconds after the runner came back. Nothing was
paid, and it worked minutes later.

## Sessions of a second app

`media/ffmpeg-live` takes live video, which no OpenAI, Anthropic or TypeSafe SDK does, so no public endpoint serves it. Four
sessions were opened on the embedded engine, by the capability probes' actor. Each opened in 0.3 seconds or less, and
closed as asked, the longest after 48 seconds and 16 payments. The app answered `/status` through the session. No video
was sent.

## Cost

Seventeen sessions, 629 seconds, brought in $0.8387 and cost $0.00000026: both apps advertise what look like test prices.
All 21 prepaid balances on the stack equal their credits less their charges, with nothing held.

## Not covered

The runner dropping while the fix is in place, video through a session, more than one voice runner, the `direct` style on
a live runner, and an hour-long session.
