# Every paid suite on empty databases, on 22 December 2026

The paid suites were run again on the change that starts every database empty, with Builder Core `1b26324`
(`0.4.3.dev2+g1b26324d`, the candidate for `v0.4.3`). Every suite gave the result of
[20 December](sdk-live-2026-12-20.md), two of them at the second try, for the reasons below.

## Setup

The Compose stack in `deploy/livepeer/gateway` under a project name of its own, so every volume was new: Batteries
`3ce0471`, the signer and discovery livepeer/node `7fafb26` (v1.0.13). `first-run.sh 1 0.50` made the grant. The gateway
image was built from `c994df5`, with git added to its first stage: the pin is a git commit until `v0.4.3` is on PyPI.
One wallet on Arbitrum One; no other signer used it at the time. Models, orchestrators and prices are those of
20 December.

The first start gave the engine's database revision `0100` and the accounting database schema 5. Users, keys and
prices were still there after each of the six later starts.

## The suites

| Suite | Model | Route | Result |
| --- | --- | --- | --- |
| `scripts/test-live-sdks.py`, OpenAI and Anthropic | Qwen | Pass-through | 14 of 14 |
| `scripts/test-live-sdks.py`, OpenAI and Anthropic | Qwen | Translated | 14 of 14 |
| `scripts/test-live-sdks.py`, OpenAI | Gemma | Pass-through | 9 of 9, at the second try |
| `scripts/test-live-sdks.py`, OpenAI and Anthropic | Gemma | Translated | 14 of 14 |
| `scripts/test-live-sdks.py`, TypeSafe | Clef-Flash | Pass-through | 2 of 2, at the second try |
| `scripts/test-live-provider.py` | Qwen | Translated | 12 of 12 |
| `scripts/test-live-provider.py` | Qwen | Pass-through | 8 of 10: OpenAI's two tool-call cases fail, as before ([QUALITY](../../docs/QUALITY.md)) |
| `scripts/test-accounting-http.py` | Gemma | Translated | All checks, at the second try |
| `scripts/test-live-extended.py`, with the four capabilities on | Qwen | Translated | 16 of 16 |
| `scripts/probe-livepeer-capabilities.py`, `--allotment-usd 0.10` | Qwen | Translated | 5 observed, 10 inconclusive, 3 unsupported: the same features as before |

**Gemma and Clef at the first try.** Eight requests over three seconds were answered 502 by `ai.nullworks.xyz`, before
it asked for a payment, for both of its apps. Nothing was paid. Gemma answered 20 seconds later.

**The accounting suite at the first try.** It stopped at its usage totals. It needs users of its own, and other suites
were using the same key at the same time. With its own users and nothing beside it, every check passed.

## Cost

The gateway's actor: $0.014905. The gateway's ledger and the engine's usage rows for that actor are equal to the last
digit ($0.014905118582746341). The probes' own allocation: $0.002495. Together $0.017400. `lpb costs verify`: 123 jobs,
133 usage rows, no difference, nothing open.

## Not covered

What 20 December did not cover: realtime (no orchestrator offered `live/voice-agent`), the vision probe, the `work`
role, Railway, failover between orchestrators, sustained load, and ticket redemption on chain. The accounting test
was not run on Qwen, where it stops for a reason in the runner.
