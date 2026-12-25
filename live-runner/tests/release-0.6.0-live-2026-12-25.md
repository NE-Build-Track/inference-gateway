# Release 0.6.0, paid, 25 December 2026

The paid suites were run on the code of v0.6.0: the image was built from files identical to `main` at `c236e0c`, with
Builder Core `v0.5.0`, FastAPI 0.168.4, and the SDKs `openai` 3.74.1, `anthropic` 2.24.0 and `typesafe-sdk` 0.7.6. The JavaScript
chats used `openai` 7.80.0. The stack is that of [23 December](release-a-main-2026-12-23.md), with its databases kept and
orchestrators found on chain.

## The suites

| Suite | Pass-through | Translated |
| --- | --- | --- |
| `scripts/test-live-sdks.py`, Qwen | 14 of 14 | 14 of 14 |
| `scripts/test-live-sdks.py`, Clef-Flash | 2 of 2 | Not offered |
| `scripts/test-live-provider.py`, Qwen | 8 of 10: OpenAI's two tool-call cases fail, as before | 12 of 12 |
| `scripts/test-live-extended.py`, Qwen, with the four capabilities on | [See below](#extended-features-on-a-pass-through-route) | 16 of 16 |
| `scripts/test-live-responses.py`, Qwen | 2 of 2 | Not run |
| Speech in two formats; transcription and translation in five each | 12 of 12 | Not offered |
| `scripts/test-live-realtime.py` | 5 of 8, twice: the runner failed every answer | Not offered |

**Finished chats are recorded as finished.** OpenAI's JavaScript SDK hangs up at the end marker, and the gateway used to take
that for a client that left early. All six chats that ran to their end were recorded as `succeeded`, with usage asked for and
without. One that was stopped halfway was recorded as `disconnected`, and charged for the 59 tokens written by then.

**An empty balance** is refused with 429 `credit_balance_exhausted`, and nothing is sent to the network.

**A gateway killed during an answer** recorded the request as `interrupted` when it was started again. The hold came back, and the
customer wasn't charged.

## What didn't pass

**Voice.** The one realtime runner on the network connects, hears and transcribes, but fails every answer with
`generation_failed`, as it did on 24 December. The fault is the runner's.

### Extended features on a pass-through route

This suite had only been run on translated routes, and it checks the form that the gateway gives answers there. Passed through,
Qwen gave the right answer in 5 of the 16 cases: parallel tools in all four, and structured output in one. The other three
structured answers ran into the suite's limit of 192 tokens. Why the reasoning and stop cases differ wasn't looked into. The suite
also expected a signature on each thinking block, which this runner doesn't send; it no longer does.

## The books

120 requests were charged $0.078528934 in all. Every balance equals its credits less its charges, with nothing held. The
gateway's allowance fell by $0.0176. `lpb costs verify`: 789 jobs, no difference; the cost of one was still open.

## Not covered

Gemma had no runner, so neither did `scripts/test-accounting-http.py`: on Qwen it stops at the first tool call, for a reason in the
runner. Nor were images, embeddings, moderation and the other B2 endpoints, `scripts/probe-livepeer-capabilities.py`, long voice
sessions, failover between orchestrators, sustained load, or ticket redemption on chain.
