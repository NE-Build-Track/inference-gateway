# Public and admin APIs, with prepaid balances

Status: accepted by the owner on 22 December 2026. Release A is built and tested live. Release B1 is
[built and tested live](../../../live-runner/tests/release-b1-live-2026-12-23.md); B2 ([images](../../product-specs/images.md)
and the [text endpoints](../../product-specs/text-endpoints.md)) is built and tested on [mock runners](../../../live-runner/mock/README.md). Release C is not started.
The sections on release A describe the gateway as it was before the work.

The gateway has one port. It serves customers' SDKs and operator reports together, and users, keys and prices
can be changed only from the command line. Nothing stops a customer who spends more than they can pay for.

This plan gives the gateway two APIs in one process. The public one serves customers' SDKs. The private one serves
an admin UI. It also adds prepaid balances, and lists the SDK endpoints to add next.

## Agreed with the owner

- Builder Core stays embedded. Its own HTTP API is served on the private port, so its features aren't rewritten.
- The public API follows the OpenAI, Anthropic and TypeSafe SDKs.
- Customers keep the two usage reports that the OpenAI SDK can call. The other seven move to the private port.
- Customers prepay. An administrator tops up their balance through the admin API. Card payments come later.
- Retail prices live in the gateway database. Livepeer network costs are read-only.

## Releases

| Release | Contents |
| --- | --- |
| A | The private port, the admin API and prepaid balances |
| B | The 14 new SDK endpoints and their price units |
| C | Customer top-ups through a payment provider such as Stripe |
| Later | Video, files, batches, stored responses, more Realtime; `/v1/live` once a runner serves it |

## The two ports

| Port | Paths | Callers | Credentials |
| --- | --- | --- | --- |
| Public, 8000 | `/v1/...`, `/healthz`, `/readyz` | Customers' SDKs | Customer keys |
| Private, 8001 | `/admin/...` | The admin UI's server | Gateway keys with the `admin` permission |
| Private, 8001 | `/builder/v1/...` | The admin UI's server | Builder Core keys |

- The private port is off unless `GATEWAY_ADMIN_PORT` is set. It binds to `127.0.0.1` unless
  `GATEWAY_ADMIN_HOST` says otherwise, and needs `GATEWAY_ACCOUNTING_DB`.
- The public app never mounts or imports the admin routes. A private path on the public port is a 404.
- The admin UI's server holds both keys. They never reach a browser.
- `/builder` serves an allow-list of Builder Core's routes, so a route added by an upgrade stays closed until
  someone opens it. Left out: `POST /v1/jobs`, `POST /v1/sessions`, `/v1/sessions/{id}/app/...`,
  `POST /v1/jobs/{id}/usage` and `GET /v1/jobs/{id}/result`. The first three run work that no customer pays for. The
  gateway makes the fourth call itself. The fifth returns a model's answer.

## Release A: the admin API

| Endpoint | What it does |
| --- | --- |
| `GET`, `POST /admin/users` | List or create users |
| `GET`, `PATCH /admin/users/{id}` | Read, rename, disable or enable a user, or change how they are billed |
| `GET /admin/users/{id}/balance` | Balance, amount held by running requests, amount available |
| `GET`, `POST /admin/users/{id}/credits` | List top-ups, or add one |
| `GET`, `POST /admin/users/{id}/keys` | List or create keys; the secret is shown once |
| `POST /admin/keys/{id}/rotate`, `/revoke` | Replace or end a key |
| `GET`, `POST /admin/prices` | List prices, or set a model's price |
| `POST /admin/prices/{version}/retire` | Stop selling a model at that price |
| `GET /admin/requests`, `/admin/requests/{id}` | Requests with their charges and Builder Core job ID |
| `POST /admin/requests/{id}/adjustments` | Credit or correct one request |
| `POST /admin/requests/{id}/reconcile` | Look up the network cost again |
| `GET /admin/usage`, `/costs`, `/wholesale` | The reports now at `/v1/gateway/...` |
| `GET /admin/audit` | Who changed what, and when |

The two Anthropic-shaped reports move to the private port at the paths they have today. The command line keeps
working and calls the same functions.

The audit log is append-only. It holds the time, the key ID, the action and the target, never a secret.

## Release A: prepaid balances

A balance is a user's top-ups, less their charges, plus or minus adjustments.

- **Top-up.** Takes an amount, a reason and an operation ID. Repeating an operation ID adds the money once, and
  reusing it with a different amount is an error. A correction is a negative top-up. Records are never edited.
- **Admission.** Each running request holds a fixed amount of the balance. A request starts only if the available
  balance covers its hold. The check and the hold are one database transaction, so simultaneous requests can't
  spend the same money.
- **Settlement.** The real charge replaces the hold. A request that costs more than its hold is still charged in
  full, so a balance can go slightly below zero. The next request is then refused.
- **Release.** A request that ends without a charge gives its hold back, including after a crash. If its usage is
  found later, it is charged then.
- **Realtime.** A session holds its time so far plus one minute, and extends the hold as it runs. When the balance
  can't cover the next minute, the session ends with an error event.
- **Currency.** A balance has one currency. A model priced in another is refused.
- **Free models.** A model priced at zero needs no balance.

| SDK | Answer when the balance is too low |
| --- | --- |
| OpenAI | 429, type `insufficient_quota`, code `credit_balance_exhausted`, [as OpenAI answers](https://developers.openai.com/api/docs/guides/error-codes) |
| Anthropic | 402, `billing_error` |
| TypeSafe | 402 |

The refusal comes before a runner is chosen, so nothing is paid. It carries `x-should-retry: false`, because the OpenAI
SDK otherwise retries every 429.

**Existing users.** The upgrade marks them `unlimited`, which is how they work today; otherwise all of them would
stop at a zero balance. New users are `prepaid`. An administrator can change either.

## Release A: prices

The database becomes the only source of prices. The catalog file prices a model only when the database has never
had a price for it. After that, a different price in the file logs a warning and changes nothing. This reverses
today's rule, where the file wins at each restart and `gateway prices set` refuses a model the file prices.

Today a model without a price stops the gateway from starting. That must become a warning, or retiring a price
would break the next restart. An unpriced model isn't listed, and requests for it are refused by name.

## Release B: new SDK endpoints

| Endpoint | Charged by |
| --- | --- |
| `POST /v1/audio/transcriptions` | Audio minute or tokens |
| `POST /v1/audio/translations` | Audio minute |
| `POST /v1/audio/speech` | Input character |
| `POST /v1/images/generations`, `/edits`, `/variations` | Image |
| `POST /v1/embeddings` | Input tokens |
| `POST /v1/decisions` | Tokens |
| `POST /v1/moderations` | Request, or free |
| `POST /v1/completions` | Tokens |
| `POST /v1/responses/compact` | Tokens |
| `POST /v1/responses/input_tokens`, `POST /v1/messages/count_tokens` | Request, or free |
| `GET /v1/models/{model}` | Free; the gateway answers it |

The owner agreed on 23 December 2026 to build this in two parts, because only audio has runners on the network today:

- **B1:** prices by audio minute and by character, then transcription, translation, speech and the model lookup.
- **B2:** images first ([issue 40](https://github.com/NE-Build-Track/inference-gateway/issues/40)), then
  embeddings, decisions and the rest. It was to wait for runners; the owner then chose to build it now, on
  [mock runners](../../../live-runner/mock/README.md).

On 23 December 2026 the network's two audio runners were asked directly, with a 5.5-second recording:

| Runner | What it returns | How to charge |
| --- | --- | --- |
| Whisper, transcription and translation | `json` and `verbose_json` report `usage` as a duration, in whole seconds (6). `text` and `srt` report nothing. `stream` is ignored | Those seconds, at a price per minute, as realtime sessions have |
| Kokoro, speech | `mp3` and `wav` audio, with no usage. `stream_format: "sse"` is ignored. One `pcm` request failed; the cause isn't known | The characters of `input`, which the gateway counts, at a new price per million characters |

What follows from it:

- Builder Core refuses a request body over 8 MiB, and OpenAI takes audio files up to 25 MB. B1 keeps 8 MiB and says so;
  more needs a change in Builder Core.
- The gateway ignores both runners today: their metadata has `stream_usage: "none"` and the runtime name `proxy`, which the
  [contract](../../../live-runner/README.md) didn't have. All three are now in it.
- Each price unit ships with the first endpoint that charges by it, so no release has a price that nothing uses.

Each endpoint needs a runner that serves it, an entry in the runner metadata, and a section in the
[compatibility contract](../../product-specs/compatibility.md). Audio and images also need multipart requests and
a review of the 8 MiB body limit. Decisions accept only inline images, as System One does.

## Release C: card payments

The payment provider should notify the server behind the customer's payment page, not the gateway. That server
checks the notification and calls `POST /admin/users/{id}/credits` with the ID of the payment session as the operation
ID, so a repeated notification adds money once. The gateway then holds no payment-provider secrets, and its public
port stays SDK-only. Customers need a page to pay on.
The [card payments plan](card-payments.md) has the details and waits for the owner's answers, as does the plan for the [admin page](admin-ui.md).

## Acceptance for release A

- Every `/admin` and `/builder` path is a 404 on the public port, whatever key is sent.
- The private port refuses customer keys, and refuses every request without a key.
- Builder Core's paid routes are unreachable on the private port.
- With money for one hold, two simultaneous requests give one answer and one refusal.
- A refused request creates no Builder Core job.
- A repeated top-up adds money once. A balance always equals the sum of its records.
- A realtime session ends when the balance runs out.
- After a crash, no hold remains and no charge is lost.
- An upgraded database keeps serving its existing users.
- The OpenAI SDK still reads a customer's own usage and costs on the public port.
- `make check` passes. One paid request on each route mode passes with a prepaid user.

## Work for release A

- [x] Limit the token counts a runner can report
      ([#30](https://github.com/NE-Build-Track/inference-gateway/issues/30)). A wrong count could now empty a balance.
- [x] Accept null cache counts on Anthropic routes. They fail the request today, after the runner was paid.
- [x] Answer 503 when the operator's own allowance is spent, or 502 if an earlier attempt was paid: a 503 promises
      that nothing ran. The log names the cause.
- [x] Add balances, top-ups and holds to the ledger, with a migration, and to the command line.
- [x] Check the balance on validated, native and realtime routes.
- [x] Make the database the source of prices.
- [x] Add the admin API and its audit log, then move the seven reports.
- [x] Serve the private port from the same process, and stop it before the engine.
- [x] Serve Builder Core's app on it.
- [x] Update the accounting, catalog, compatibility and operations documents, and the Compose files.
- [x] Run the paid checks on a pass-through and a translated route
      ([22 December](../../../live-runner/tests/prepaid-live-2026-12-22.md)).
- [x] Run every paid suite on the whole release, with a crash and a disconnect
      ([22 December](../../../live-runner/tests/release-a-live-2026-12-22.md)).
- [x] Run the paid check on a realtime route, until the balance ran out
      ([22 December](../../../live-runner/tests/realtime-live-2026-12-22.md)).
- [x] Run every paid suite on the merged code
      ([23 December](../../../live-runner/tests/release-a-main-2026-12-23.md)).

## Checked so far

On 22 December 2026 a throwaway script ran the gateway and Builder Core 0.4.0's app over one test engine. Eight
Builder Core read routes answered 200 with an admin key and 401 without one, and were 404 on the gateway. It opened no
real ports and ran no paid job. The test suite now proves the rest with a fake runner: Builder Core's app under
`/builder` on a real port, both servers stopping cleanly, and its first admin key created while the gateway runs.

## Early disconnects

A customer who leaves a stream early [is charged](../../product-specs/sdk-alterations.md#a-client-that-leaves-early) for what
the runner had reported. The owner agreed on 23 December 2026 to do this before release B.

## Settled on 22 December 2026

- A hold is a fixed amount set with each price, $0.05 by default. A larger hold means less overspending but fewer
  simultaneous requests on a small balance.
- When the operator's own Livepeer allowance runs out, customers get 503. They used to get 429 `insufficient_quota`,
  which would look like their own balance is empty.
