# Release A again after review, on 22 December 2026

Six review comments changed how requests are admitted and how voice sessions end, so every paid suite was run again. The
results are those of [the first run](release-a-live-2026-12-22.md) and [the voice run](realtime-live-2026-12-22.md). The
balance fixes were also tested live.

The stack is the same one, with its databases kept. The image was built from a local merge of `45b5198` and `main` at
`d374dca`, with `livepeer-builder` 0.4.3. Voice sessions ran beside the text suites.

## The suites

| Suite | Result |
| --- | --- |
| Prepaid balances and the admin API | All checks |
| `scripts/test-live-sdks.py`, pass-through: Qwen, Gemma, Clef-Flash | 25 of 25 |
| `scripts/test-live-sdks.py`, translated: Qwen, Gemma | 28 of 28 |
| `scripts/test-live-provider.py`, Qwen | Translated 12 of 12. Pass-through 8 of 10: OpenAI's two tool-call cases, as before |
| `scripts/test-accounting-http.py`, Gemma | All checks |
| `scripts/test-live-extended.py`, Qwen | 16 of 16 |
| `scripts/probe-livepeer-capabilities.py`, Qwen | The same features; `parallel_tools` at the first try |
| `scripts/test-live-realtime.py`: `openai` 3.52.0, its beta client, and 1.76.0 | 9 of 9 each |
| Voice sessions: silent for 45 seconds, out of money, and 150 seconds | All charged exactly |
| The gateway killed during an answer, and during a voice session | Holds came back; neither customer was charged |

## The fixes, live

| Check | Result |
| --- | --- |
| A price that holds 0, and an empty balance | 429 |
| The same price, one cent, two requests at once | Both answered and charged |
| A price that holds 0, in euros, and a balance in dollars | 429, not charged |
| The ledger locked for 59 seconds from the start of a voice session | 1011 `balance_unavailable` at 59 seconds. Charged $0.08 for 60 seconds; the hold came back |
| The ledger locked for 14 seconds across a balance check | The session went on for 71 seconds and was charged for them |

## Cost

The gateway's requests cost $0.014172, and the probes a little more. Over both runs, the gateway's costs and the engine's
spent allowance are equal to the last digit ($0.028048086778679839). `lpb costs verify`: 323 jobs, no difference. All 44
prepaid balances equal their credits less their charges, with nothing held.

## Voice again, after the second review

A second review changed how voice sessions end: nothing passes in either direction once the charged time stops. Three
sessions ran on 23 December on an image built from `3c191e9` and `main` at `d374dca`.

| Session | Result |
| --- | --- |
| `scripts/test-live-realtime.py`, `openai` 3.52.0 | 9 of 9 |
| $0.13 of credit, with the client still sending audio | The error event, then 1008 after 60 seconds. Charged for 61, the last one started |
| `max_session_seconds` set to 40, with the client still sending audio | 1008 `session_expired` at 40 seconds. Charged for 40 |

Each charge was exact and nothing stayed held. `lpb costs verify`: 399 jobs, no difference. The client can't see what the
runner receives after the charge stops, so that part has automated tests only. The text suites weren't repeated.

## Not covered

Impossible token counts, since no runner reported one, and a voice session cancelled while it is admitted: both have
automated tests only. So does a dropped runner connection. A ledger still locked when a session ends wasn't tried; from
the code, [the charge is lost](../../docs/exec-plans/tech-debt-tracker.md).
