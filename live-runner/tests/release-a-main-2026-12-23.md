# Every paid suite on `main`, on 23 December 2026

After release A was merged, every paid suite was run on its code: the image was built from files identical to `main` at
`352ffe0`, with `livepeer-builder` 0.4.3. The stack is that of [the first run](release-a-live-2026-12-22.md), with its databases
kept. Voice sessions ran beside the text suites.

## The suites

| Suite | Result |
| --- | --- |
| Prepaid balances and the admin API | All checks |
| `scripts/test-live-sdks.py`, pass-through: Qwen, Gemma, Clef-Flash | 25 of 25 |
| `scripts/test-live-sdks.py`, translated: Qwen, Gemma | 28 of 28 |
| `scripts/test-live-provider.py`, Qwen, translated | 12 of 12 |
| `scripts/test-live-provider.py`, Qwen, pass-through | 7 of 10, then 8 of 10: OpenAI's two tool-call cases fail, as before. The third failure is [below](#a-signer-that-didnt-answer) |
| `scripts/test-accounting-http.py`, Gemma | All checks |
| `scripts/test-live-extended.py`, Qwen | 16 of 16 |
| `scripts/probe-livepeer-capabilities.py`, Qwen | The same result for every feature |
| `scripts/test-live-realtime.py`: `openai` 3.52.0, its beta client, and 1.76.0 | 9 of 9 each |
| Voice sessions: silent for 45 seconds, 150 seconds, a 40-second limit, and out of money | All charged exactly; the last at the second try, [below](#a-runner-that-dropped-the-connection) |
| The gateway killed during an answer, and during a voice session | Holds came back; neither customer was charged |
| Zero holds, another currency, and a locked ledger | As in [the rerun](release-a-rerun-2026-12-22.md) |
| $0.01 added to the gateway's allowance through `/builder`, sent twice | Added once, with no restart |

## A runner that dropped the connection

The first out-of-money session ended after 45 seconds, before its money did. The runner's connection had dropped (1006). The
gateway closed the session with 1011 and charged $0.06, exactly 45 seconds. This had been covered only by automated
tests. A second session ran out of money as it should, after 60 seconds, and was charged for 61.

## A signer that didn't answer

One pass-through request got a 502 after 23 seconds. The signer had failed three times to save its accounting event
(`payment withheld`), and Builder Core gave up waiting. No runner was paid and the customer wasn't charged. An image build
was running on the same machine, so a slow disk is the likely cause; that wasn't proved.

The clearinghouse took $0.000138720547458286 from the allowance all the same. Builder Core couldn't match it to the job, so
both report that job's cost as 0, and neither `lpb costs verify` nor `lpb costs open` mentioned it 20 minutes later. It is
in the [debt tracker](../../docs/exec-plans/tech-debt-tracker.md).

## Cost

The allowance fell by $0.0155, and the probes cost a little more. The gateway's costs over all runs, plus that one charge,
equal the engine's spent allowance to the last digit ($0.043542638935326739). `lpb costs verify`: 562 jobs, no difference.
Every prepaid balance equals its credits less its charges, with nothing held.

## Not covered

Impossible token counts, a voice session cancelled while it is admitted, and a ledger still locked when a session ends. Nor
were Railway, the `work` role, the vision probe, failover between orchestrators, sustained load, or ticket redemption on
chain.
