# Prepaid balances and the admin API on the live network

On 22 December 2026 a prepaid user, set up entirely through the admin API, paid for one request on a pass-through route
and one on a translated route. Both were charged exactly for their usage. Realtime wasn't paid for, because no
orchestrator offered a voice runner.

## Setup

A new Compose stack from `deploy/livepeer/gateway`, with new volumes and credentials: a $1 grant, $0.50 allotted, the
private port on, and one catalog file with a model for each route mode. The gateway image was built from `d0b8dd0`,
with Builder Core `v0.4.0`. Prices were 0.5 in, 0.1 cached and 3 out per million tokens, with the default $0.05 hold.

| Route | Model | App | Client |
| --- | --- | --- | --- |
| Pass-through, streamed | `qwen3.8-27b` | `blueclaw/chat/qwen3.8-27b` | OpenAI SDK 3.52.0 |
| Translated | `gemma4:26b` | `anlivepeer/chat/gemma4-26b` | Anthropic SDK 0.125.0 |

## Results

| Check | Result |
| --- | --- |
| Zero balance | OpenAI 429 `credit_balance_exhausted`; Anthropic 402. No Builder Core job was created |
| The same $0.06 top-up sent twice | Added once |
| Two requests at once with money for one hold | One answer, one refusal |
| Pass-through charge, 59 tokens in and 32 out | $0.0001255, exact |
| Translated charge, 20 tokens in and 3 out | $0.000019, exact |
| Balance afterwards | Credits less charges, with nothing held |
| Realtime with no runner online | 503 and no charge; the hold came back |
| OpenAI SDK's cost report, with the customer's key | Equals the two charges |
| `/admin` and `/builder` on the public port | 404 |
| The customer's key on the private port | 403 and 401 |
| Gateway stopped and started | Stopped in 1 second with exit code 0; the balance was unchanged |
| A copy of the 20 December database, version 5 | Upgraded to 7: 246 requests and the same charges; its users are `unlimited` |

**What it corrected.** The first Builder Core key belongs to the tenant `default`, so its job and cost lists were empty.
The [admin API page](../../docs/product-specs/admin-api.md#builder-cores-api) now says how to make a key that sees the
gateway's jobs, and which routes need a further token. The offline test had used `default` for both, and no longer does.

## Cost

The two requests cost $0.000257 on the network: $0.000138 for Qwen and $0.000119 for Gemma. The gateway's figures equal
what Builder Core reports as spent from the allotment. At these prices the customer paid $0.0001445, less than the
requests cost, because Qwen is bought by the second and Gemma by the call.

## Not covered

A paid realtime session and its end when the money runs out, a crash during a paid request, and the routes for tenants,
grants and the wallet.
