# Builder Core `releases/m4` repin and failure recovery (ISS-28)

Move the embedded engine from `719378f` (17 November 2026) to `c180610` (14 December 2026), taken
from PyPI as `livepeer-builder==0.3.0rc3`, the tag at that commit, and
answer a failed job from the engine's own `recovery` in place of the gateway's lists of failure
kinds. The move crosses the engine's removal of the shared allocation (its D82), its domain-language
renames (D83) and its failure classification (D71).

Update, 17 December 2026: the pin has moved on to the M4 final release, `livepeer-builder==0.3.0`
(tag `v0.3.0` at `55cbce8`, 17 December), published to PyPI after the candidate ran against a
clearinghouse and Batteries. `make check` passes on the new lockfile; nothing else in this plan
changes.

Update, 19 December 2026: the pin has moved on to `livepeer-builder==0.4.0` (tag `v0.4.0` at `898d4c6`),
costs by payment id. One test fixture changed: a paid `RunnerCallError` carries `payments` where it carried
`manifest_ids`. No gateway code changed. `make check` passes; no paid run has happened on it.

Update, 22 December 2026: the pin has moved on to `livepeer-builder==0.4.3` (tag `v0.4.3` at `357f8fe`), whose database
starts empty at migration `0100` (Core D90). The accounting database starts empty too. Moving a deployment from the
shared allocation is out of this plan: there is no way up from an earlier database.

Update, 22 December 2026: a spent allowance no longer answers 429 as this plan says. It follows the other `admin`
failures, by the [public and admin APIs plan](public-and-admin-apis.md).

## Acceptance

Allocation:

- Every job runs as one engine actor, `GATEWAY_ACTOR_ID`, in the tenant `GATEWAY_TENANT_ID`, whose
  id is the id of the grant that pays for it. Gateway users stay in the gateway's own ledger.
- At startup the gateway allots that actor `GATEWAY_ALLOTMENT_USD` from the grant. A restart, and a
  changed amount, move no money again.
- Startup refuses, before the engine database is opened, without `GATEWAY_ALLOTMENT_USD`, without
  the signer, discovery, secret-key or payment settings (Batteries, or a clearinghouse with
  `LPB_ROLE=work`), with an in-memory database, or with the `clearinghouse` role. A failed allotment stops the engine the gateway opened. No refusal
  repeats a configured value.
- An actor with no allocation is a 503: no runner was called and nothing was paid.

Recovery, on validated and native routes alike, before response headers:

| Engine `recovery` | Client gets |
| --- | --- |
| `retry` | 503 |
| `admin`, spent allowance | 429 `insufficient_quota`, whatever was paid |
| `admin`, otherwise | 503 when nothing was paid, else 502 |
| `check` | 504 for a timeout, else 502; never 503 |
| `fix_request` | 400 `invalid_request_error` |
| `final`, or a value the gateway doesn't know | 502 |

- The failure kind and reason choose only between answers that give the same advice.
- An engine error raised before any job exists: on validated routes, a 503 only for the engine's admission limit, a
  missing allocation or an unavailable payment provider, otherwise a 502; on native routes, always a 503.
- No public error repeats the engine's or the runner's text.
- The gateway still never retries.

## Decisions

- **One actor, not one per user.** The gateway already ran every job as one server-controlled
  actor and keeps identity, prices and charges per key in its own ledger, so a network allocation
  per user would enforce nothing the ledger doesn't. Core's upgrade note names this form: "run every
  job as one actor and allot that one". Revisit if a user's network spend must be capped by the
  signer. Confirmed by the owner on 14 December 2026.
- **The gateway allots, at startup.** Allotment is an admin command with no `lpb` subcommand, and
  an embedded engine serves no REST. The amount is part of the command's reference, so a repeat is
  answered from the engine's record and a changed amount finds the actor allotted.
- **Capability probes pay as their own actor** (review of the pull request, 14 December 2026). The
  probe script builds a second engine on its own database, and an engine finds an allocation only
  in its own records: borrowing the gateway's actor would allot the gateway's amount from the grant
  again on every run. The probes take `--allotment-usd` for the actor `capability-probe` and keep
  their database in `--state-dir`. `first-run.sh` takes the gateway's share as a second argument,
  so a grant can keep some back.
- **The `both` and `work` roles.** `work`, which pays through a payment clearinghouse, was refused until
  it had been run against one; it has been accepted since 15 December.
- **A spent allowance stays 429 after a paid attempt.** The engine still says `admin`, and the
  compatibility contract already promised it.
- **No new wire shape.** `check` and `final` share today's 502 body. Telling a client "it may have
  run" in words is left to the owner.

## Client-visible changes

| Case | Before | Now |
| --- | --- | --- |
| A runner dropped the connection after the request went out, nothing paid | 503 | 502 |
| A capacity or payment refusal after such an attempt, or after an unpaid timeout | 503 | 502 |
| A capacity or payment refusal after a paid attempt | 503 | 502 |
| A payer the signer no longer authorizes, after a paid attempt | 503 | 502 |
| The runner's own 4xx on a validated route | 502 | 400 |
| Native: the runner's own 4xx raised as a failed job | 503 | 400 |
| Native: a runner error, or a job given up with nothing paid | 503 | 502 |

Native routes return a runner's HTTP error as the response, so the two 4xx and 5xx native rows are
reached only when the engine fails the job instead.

## Work

- [x] Repin; `uv.lock` resolves the engine from PyPI as `livepeer-builder` 0.3.0rc3 and the SDK as
      `livepeer-gateway` 1.1.0.
- [x] `application_id` to `tenant_id`; drop the shared-allocation settings; allot at startup.
- [x] Read `recovery` in both backends; tests for every value on both, with `FakeEngine` and the
      real engine.
- [x] Compose, `.env.example`, `first-run.sh` and the documents.
- [x] Run the stack: `first-run.sh` against a Clearinghouse, a first start that allots, a restart,
      and paid jobs on both route modes ([17 December](../../../live-runner/tests/sdk-live-2026-12-17.md)).
- [ ] Migrate the deployed gateway: see [deployment](../../../deploy/livepeer/README.md).

## Verification

`make check`. The `work` role ran against a payment clearinghouse on 15–16 December: the first start
allotted and one paid job reached `applied`. On 17 December the first allotting start, a restart that allotted
nothing twice, and paid jobs on both route modes passed against Batteries. `scripts/smoke-livepeer.py` passes.

## Unresolved

- Top-up and revocation of the gateway actor's allocation have no gateway command. Since 22 December the private port
  [serves both](../../product-specs/admin-api.md#add-to-the-gateways-allowance).
- After a lost engine database or probe state directory, repeating the same allotment should find the
  same allocation again at Batteries. Only a fake provider has shown it; see
  [operations](../../OPERATIONS.md#the-engine-database-with-batteries).
