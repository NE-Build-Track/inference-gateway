# Leaving a stream early, on 23 December 2026

A client that leaves a streamed answer early is now
[charged for what the runner had reported](../../docs/product-specs/sdk-alterations.md#a-client-that-leaves-early). This was checked
with the official SDKs on the stack of [the run on `main`](release-a-main-2026-12-23.md), on open-pool's Qwen (vLLM) and
Gemma. Each client left after 40 events.

| Check | Result |
| --- | --- |
| Chat, passed through: Qwen, Gemma; asking for usage and not | Charged for 39 to 61 output tokens |
| Chat, translated: Qwen, Gemma | Charged for 39 to 62 output tokens; 143 and 151 on a busy machine |
| Anthropic Messages, translated: Qwen, Gemma | Charged for 48 and 39 output tokens |
| Anthropic Messages, passed through: Qwen | Charged for its 61 input tokens only |
| Finished streams, both kinds of route | Usage once at the end if asked for, otherwise none; charged for all 40 tokens |

Both runners honor `continuous_usage_stats`. Every prepaid balance equals its credits less its charges, with nothing held.

The gateway reads a little ahead of the client, and charges for what it read. The two high counts came from the first
requests after a restart, while the test suite ran on the same machine. Six repeats on a quiet one gave 39 to 62.

Three Gemma requests failed, none because of the new field. Two got a 503 because the runner's slots were still taken by
clients that had just left. One got a 502: the signer didn't answer, as in
[the earlier run](release-a-main-2026-12-23.md#a-signer-that-didnt-answer), again under load. No customer was charged for them.

Not covered: a runner that refuses the field, and one that ignores it.
