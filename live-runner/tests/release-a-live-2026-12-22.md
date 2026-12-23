# Every paid suite on release A, on 22 December 2026

The paid suites were run on release A as it will be once merged: prepaid balances, prices in the database, the admin
API and Builder Core's own API. Every suite gave [the morning's results](one-schema-2026-12-22.md), now with prepaid
customers. A crash and an early disconnect during a paid answer were tested for the first time. Realtime wasn't paid
for, because no orchestrator offered `live/voice-agent`; it came online [later that day](realtime-live-2026-12-22.md).

## Setup

A new Compose stack from `deploy/livepeer/gateway`, with new volumes and credentials: a $1 grant, $0.50 allotted, and the
private port on. The gateway image was built from a local merge of `d3df960`, the head of the last pull request, and
`main` at `d374dca`, with `livepeer-builder` 0.4.3 from PyPI. The merge had no conflicts.

Models and orchestrators are those of [20 December](sdk-live-2026-12-20.md). A catalog file set each model's first
price, at 0.5 in, 0.1 cached and 3 out per million tokens, and three restarts changed the routes. Each suite had its own
prepaid customer with $1, made through the admin API.

## The suites

| Suite | Model | Route | Result |
| --- | --- | --- | --- |
| Prepaid balances and the admin API, as in [the first run](prepaid-live-2026-12-22.md) | Qwen, Gemma | Both | 17 of 18, below |
| `scripts/test-live-sdks.py`, OpenAI and Anthropic | Qwen | Pass-through | 14 of 14 |
| `scripts/test-live-sdks.py`, OpenAI and Anthropic | Qwen | Translated | 14 of 14 |
| `scripts/test-live-sdks.py`, OpenAI | Gemma | Pass-through | 9 of 9 |
| `scripts/test-live-sdks.py`, OpenAI and Anthropic | Gemma | Translated | 14 of 14 |
| `scripts/test-live-sdks.py`, TypeSafe | Clef-Flash | Pass-through | 2 of 2 |
| `scripts/test-live-provider.py` | Qwen | Translated | 12 of 12 |
| `scripts/test-live-provider.py` | Qwen | Pass-through | 8 of 10: OpenAI's two tool-call cases fail, as before ([QUALITY](../../docs/QUALITY.md)) |
| `scripts/test-accounting-http.py` | Gemma | Translated | All checks |
| `scripts/test-live-extended.py`, with the four capabilities on | Qwen | Translated | 16 of 16 |
| `scripts/probe-livepeer-capabilities.py`, `--allotment-usd 0.10` | Qwen | Translated | The same features as before; `parallel_tools` was observed at the second try |

**The one miss was the test's.** It expected two engine jobs and found three. The third was the refused realtime attempt,
which failed with `no_offering` and paid nothing.

## A crash and a disconnect

Both on Gemma, translated and streamed, with a prepaid customer.

| Check | Result |
| --- | --- |
| A running request | Holds $0.05 |
| The customer disconnects after a few chunks | `disconnected`; the hold came back; not charged. The network was paid $0.00012 |
| The gateway is killed with SIGKILL after a few chunks | The customer's stream broke. The gateway was ready 2 seconds after it was started again, the request was `interrupted`, and the hold was back |
| The next request | Answered and charged |
| The killed request's network cost | $0.00012, reported about 5 minutes later. The customer wasn't charged |

An answer cut off before its usage arrives is free to the customer and paid for by the operator. That is a
[known gap](../../docs/product-specs/sdk-alterations.md#known-gap-a-client-that-disconnects-early-isnt-charged).

## Cost

The gateway's actor: $0.013876. The gateway's report, the engine's costs and the engine's spent allowance are equal to
the last digit ($0.013876174813697005). `lpb costs verify`: 107 jobs, no difference, nothing open. With the probes, the
run cost about $0.017.

All 12 prepaid balances equal their credits less their charges, with nothing held. Customers were charged $0.01175, less
than the network cost at these example prices.

## Not covered

A paid realtime session and its end when the money runs out, the routes for tenants, grants and the wallet, the vision
probe, the `work` role, Railway, failover between orchestrators, sustained load, and ticket redemption on chain.

The refused realtime attempt got its 503, and Uvicorn also logged `ASGI callable returned without completing handshake`.
Whether that line is new wasn't checked.
