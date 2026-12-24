# Users, usage and accounting

The gateway supports multiple users and API keys in one process. Set
`GATEWAY_ACCOUNTING_DB` to a durable SQLite file to enable registry authentication and
accounting. Compose defaults to `/data/gateway.db`. The CLI and HTTP server use the same
file. Users, keys and prices are
managed from the CLI or through [the admin API](../product-specs/admin-api.md) on its private port. The public port has
no endpoint that changes them.

## Identity

A user can own several keys. Each key has a stable ID, name, SHA-256 hash, permissions,
creation time, optional expiry, and revocation flag. Secrets contain 256 random bits and
are shown only when issued or rotated. They are not saved in the database or logs.

| Permission | Access |
| --- | --- |
| `inference` | Call the OpenAI, Anthropic and System One endpoints, hold realtime sessions and list models |
| `reports` | Read the owner's usage and retail charges across their keys |
| `portal` | [The customer portal's endpoints](../product-specs/admin-api.md#for-the-customer-portal) on the private port. On the public port, [a model for a customer it names](../product-specs/admin-api.md#call-a-model-for-a-customer), who pays |
| `admin` | Everything above across users, and the whole [admin API](../product-specs/admin-api.md) |

A reporting key is user-scoped, not limited to its own key ID. Filters never broaden its
access. Revocation and user disabling take effect on the next request; an admitted
request can finish. Rotation atomically issues a replacement and revokes its predecessor.
Historical records retain their original user and key IDs.

Registry mode rejects anonymous requests and cannot be combined with `GATEWAY_API_KEY`.
When `GATEWAY_ACCOUNTING_DB` is absent, the original shared-key/anonymous development
mode remains available, without reporting endpoints.
The one upstream payment allocation, held by the gateway's single engine actor, is independent of gateway user identities.

## Retail is independent of wholesale

Retail charges use the gateway's price version captured before dispatch. Input, cached
input, and output rates are per million tokens. Missing cached rates use the input rate.
A later price change never changes an existing request's rate. Cached input is a subset
of total input, not an additional token count. Missing cache details are treated as no
reported cache discount. Thinking output has no separate rate: a runner's completion tokens, which
can include it, are charged at the output rate.

The charge is:

```text
((input - cached_input) * input_rate
 + cached_input * cached_rate
 + output * output_rate) / 1,000,000
```

Calculations use Decimal, rounded per request to nine decimal places with half-even
rounding. Reports sum those recorded charges, not rounded display values. Currencies
are grouped separately; there is no implicit currency conversion. Gateway report amounts
are decimal strings without an exponent. OpenAI cost reports use JSON numbers; use gateway reports for exact
financial arithmetic. Anthropic cost amounts are decimal strings in USD cents.

A [realtime session](../product-specs/realtime.md#what-it-costs) is charged by time instead: `seconds * per_minute / 60`,
rounded the same way. [Speech](../product-specs/speech.md#what-it-costs) is charged by the text:
`characters * per_million_characters / 1,000,000`. A [transcription](../product-specs/transcription.md#what-it-costs) is
charged like a session, for the length of its recording, and [images](../product-specs/images.md#what-it-costs) cost
`images * per_image`. Moderation is charged like speech, and [counting tokens](../product-specs/text-endpoints.md) is recorded as zero tokens. A price has one of these units, and serves only its own kind of model.

The database holds the prices. The [catalog file](../product-specs/catalog.md) gives a model its first price, and
`gateway prices set` or the admin API changes it. `gateway prices retire VERSION` stops selling a model: it isn't
listed, and new requests for it get a 400. A version is one price for good.

Verified usage is billable even if the client disconnects. Usage is persisted before the
Livepeer adapter awaits completion/reporting, so cancellation during those awaits does
not erase it. Invalid requests and missing retail prices are rejected before dispatch.
An answer the gateway refuses at its end, such as a tool call cut off by the token limit or arguments
that break a strict schema, fails but is charged for the usage the runner reported.
A dispatched request without authoritative usage remains pending; it is not assigned an
invented count or charge. A runner that reports over 10 million input or output tokens has miscounted: the customer keeps
the answer, but the count is not charged, saved or sent to the engine. The request stays pending,
and `impossible_token_count` in the log names it. A backend observation confirming no payment and no measured
usage marks the request not billable. Confirmed usage can subsequently resolve it.

Charges and adjustments are append-only. A unique constraint permits one base charge per
request. Repeated identical usage writes are harmless; conflicting usage requires an
explicit adjustment. Adjustment operation IDs prevent duplicate credits. This is accounting,
not customer payment collection: an operator adds credit by hand, and there are no invoices or card charges.

Wholesale is a separate backend observation. The backend-neutral `AccountingSource`
provides a job reference, cost status, amount/currency, usage quantities with their source,
and attempt evidence. A backend that cannot report cost returns `unavailable`. Fake
accounting explicitly reports fixture zero cost; its token counts are synthetic.

Livepeer reads Builder Core's public job and cost APIs. Its cost basis is **ticket expected
value**, not final redemption settlement. Engine usage marked `app_reported` is identified
as such; it is not relabeled as independently measured backend consumption. Paid failures
and uncertain attempts remain visible even if there is no retail revenue. A missing job
is `unknown`; absent or pending monetary evidence is null, never zero.

The gateway stores dated wholesale projections, while Builder Core remains their authority.
An administrative margin is calculated only for rows with both costs in the same currency;
unresolved rows are counted separately. Reports cover attributed gateway requests, not the
entire allocation or unattributed spend from other applications.

## Prepaid balances

A user is billed in one of two ways. New users are `prepaid`: they spend money that an operator has added. An
`unlimited` user is charged and reported in the same way, but nothing is checked and no balance changes. Users from
before balances existed are `unlimited`.

```sh
gateway credits add USER_ID 20 --reason "Invoice 41" --operation-id invoice-41
gateway users balance USER_ID
gateway users billing USER_ID unlimited     # or prepaid
```

Repeating an operation ID adds nothing, and reusing it for another amount, reason or user is an error. A negative
amount corrects an earlier credit. Credits, like charges, are never edited.

**While a request runs, it holds part of the balance**, because its cost isn't known until it ends. Without a hold, a
hundred requests sent together could each see the same last few cents. The hold is $0.05, or the price's own `hold`, for tokens and recordings.
A request starts only if the balance, less every hold, covers its own. The check and the hold are one transaction.
A price may hold 0: its requests then start while anything is left, however many run at once.

- When usage is recorded, the real charge replaces the hold. A request that costs more than it held is still charged
  in full, so a balance can go below zero.
- A request that ends without usage gives its hold back. If usage is found later, it is charged then.
- After a crash, the next start releases every hold.
- Speech holds its exact charge, which the length of its text gives before it starts.
- A realtime session holds its time so far plus one minute, and renews that every 30 seconds. When the balance can't
  cover it, the session ends, so up to a minute's money can be left over.
  If the database can't answer, the check is repeated until the time already held for runs out, and then the session
  ends. A session that holds nothing is never checked.
- A model priced at zero needs no balance. A model priced in another currency than the user's is refused.
- An adjustment to a prepaid request changes the balance too: a negative one gives money back.
  It must be in the balance's currency, so a free request priced in another one can't be adjusted; credit the user.
- Changing how a user is billed applies to later requests. A running one is settled as it started.

A refused request reaches no runner and leaves no request record. The
[compatibility contract](../product-specs/compatibility.md#when-a-prepaid-balance-is-too-low) lists the errors.

The balance is stored beside its records. It always equals the user's credits less the entries of their prepaid
requests. A client that [disconnects early](../product-specs/sdk-alterations.md#a-client-that-leaves-early)
is charged for the tokens the runner had reported by then, or for all of its speech once the audio starts.

## Durable lifecycle and recovery

Request records separate generation outcome, measured usage, retail billing and wholesale
status. They do not store prompts, generated content, tool arguments or raw backend errors.
The gateway database uses WAL, foreign keys and short transactions. It starts empty at
schema 5 and takes each later step, as a database made at schema 5 does. Any other is refused and left as it is. One process
holds a file lock for its lifetime; a second server fails instead of recovering active work.
CLI operations remain available while the server runs.

Writes never run on the event loop. One writer thread applies request and reconciliation writes in
the order they were queued, so a request's begin, job, usage and outcome land in that order. Each
write is queued before its caller waits, so cancelling a request cannot drop its outcome; a request
cancelled while its begin waits queues a `disconnected` outcome after it. Each request waits for its
own writes before it completes. Shutdown applies every queued write before releasing the database.

**A locked database or a full disk delays a charge, and doesn't lose it.** A write waits five seconds for the lock. After that, what a
request owes (its job, usage and outcome) is set aside, in order, and goes in before any other write; the loop below also tries it on
each pass. Until then no new request is admitted: clients get a 503, and nothing runs. So nobody can spend money that is already owed. Requests that
already run get their answers. What is set aside is in memory only: a gateway that is killed meanwhile loses it, and one that is stopped tries once more, then logs
each write it lost.

Key lookups and the model list's price read still run on the event loop. Each is a read that never
waits for a commit, and took about 0.4 ms, never over 0.7 ms, on a slow SSD.

On startup, unfinished local requests become `interrupted`. The reconciliation loop reads
backend evidence and retries accounting operations only. It never redispatches inference.
A job reference is saved as soon as the Livepeer stream opens. If a crash happens earlier,
the adapter searches the public engine job list by the request's operation reference, among jobs
created from one minute before the request to ten minutes after it. A job created later is not
found. Unknown records remain unresolved; discovery is not proof that a job never ran.

The loop checks due rows every five seconds, up to 100 per pass. A successful observation is
refreshed after a tenth of the request's age, and never sooner than a minute, so a young request is
checked often while corrections are likeliest. Refreshes stop once a request is settled and a day
old, or unresolved and a week old. Settled means the cost is final (`none`, `observed`, `corrected`
or `unavailable`) and the engine has the usage, or there is no usage to give it. A request is then
checked about 60 times in its first day, instead of every minute forever. Backend reads are bounded
to ten seconds per request. Errors back off exponentially, then pause after eight failures for
operator redrive. The request record exposes failure count, next reconciliation time and
last successful observation time to administrators. A failed usage report is retried by
reading the engine's recorded usage before writing, so inference is never repeated.

There is no transaction spanning SQLite and the backend. Crashes can leave incomplete
knowledge; the system retains that uncertainty and repairs it from evidence. Client
retries are separate generation requests: this version does not provide client idempotency
or response replay. Disable automatic client retries when paid uncertainty must not cause
another generation. Back up the whole gateway data volume with the service stopped,
including both the gateway and engine databases.

## Reporting API

Two reports are public, because the OpenAI SDK can call them. They take a key with `reports`, which sees its own
user, or with `admin`.

| Public GET endpoint | Result |
| --- | --- |
| `/v1/organization/usage/completions` | OpenAI-shaped usage buckets |
| `/v1/organization/costs` | OpenAI-shaped retail cost buckets |

The others are on the [private port](../product-specs/admin-api.md) and need a key with `admin`.

| Private GET endpoint | Result |
| --- | --- |
| `/v1/organizations/usage_report/messages` | Anthropic-shaped usage buckets |
| `/v1/organizations/cost_report` | Anthropic-shaped retail cost buckets |
| `/admin/requests` | Request records and exact retail ledger entries |
| `/admin/requests/{request_id}` | One request |
| `/admin/totals` | Requests, charges, network cost and margin over any number of requests |
| `/admin/usage` | Usage buckets with gateway grouping options |
| `/admin/costs` | Exact decimal retail cost buckets |
| `/admin/wholesale` | Wholesale observations and comparable margins |

These are supported subsets of provider reporting APIs, not full organization-management
implementations. Both authentication header styles work for reporting. Inference retains
its protocol-specific headers. Standard completion/message responses contain token usage;
monetary costs are retrieved separately.

Supply `start_time`/`end_time` as UTC Unix seconds, or `starting_at`/`ending_at` as timezone-aware
ISO timestamps. The interval is inclusive/exclusive, attributed by request start time.
Adjustments appear in their original request's bucket. End defaults to the current second
plus one. Use `bucket_width=1m`, `1h`, or `1d`; cost reports use `1d`. Windows are limited to
31 days and 10,000 buckets.

Request lists come oldest first. Send `order=desc` for the newest first.

`limit` is 1–1000, default 100. For bucket reports it counts buckets; for request lists it
counts requests. Follow `next_page` using the same query and `page`. Cursors preserve the
end time and pagination position, but do not freeze accounting against later reconciliation.
A request-list cursor resumes after the last request returned, so later pages never repeat or skip
one. A bucket report reads only the buckets on its page, and one page may cover at most 10,000
authorized requests; lower `limit` or narrow the window if it does. Request lists have no such cap, and neither has
[`/admin/totals`](../product-specs/admin-api.md#totals), which adds up inside the database: about 2 seconds for 300,000 requests.

Reports run in worker threads, at most two at once, so a large read never stalls inference. Each read
uses an index; schema version 4 added `entries(request_id, created, id)` and `requests(created, id)`. Version 5 added prices by the minute and the
seconds of a realtime session, which `/admin/usage` reports as `session_seconds`. Version 6 added balances, and version 7 the change log. Version 8 added speech, version 9 images, and version 10 users' email addresses and the staff member in the change log. Older gateways refuse a
newer database.
`X-Gateway-Accounting-As-Of` identifies report generation time. Request records expose the
actual wholesale observation time; it may be older. Responses use `Cache-Control: no-store`.

List filters accept repeated plain names or `[]`: `api_key_ids`, `user_ids`, `models`,
`outcomes`, `project_ids`, and `workspace_ids`. Projects and workspaces map to gateway user
IDs; they do not create separate tenant entities. Grouping uses repeated `group_by` or
`group_by[]`:

- OpenAI usage: `api_key_id`, `user_id`, `project_id`, `model`.
- OpenAI costs: `api_key_id`, `user_id`, `project_id`, `line_item`.
- Anthropic usage: `api_key_id`, `workspace_id`, `model`.
- Anthropic costs: `workspace_id`, `description`.
- Gateway aggregates additionally support `outcome` and all the dimensions above.

`line_item` and `description` identify the public model. Unknown parameters/groupings are
rejected. Usage aggregates sum known measurements and carry `gateway_unresolved_requests`.
Provider cost results omit groups with no known charge, and bucket-level unresolved counts
retain those requests. Native records show null amounts and explicit billing states.

The installed OpenAI SDK supports `client.admin.organization.usage.completions(...)` and
`.costs(...)`; construct it with `admin_api_key` as well as the gateway `base_url`. A key
with `reports` may use these methods for its own user. Anthropic reporting can be called
with HTTP; the pinned Anthropic Python SDK has no reporting resource. The HTTP contracts
are grounded in the official [OpenAI usage reference](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/usage/methods/completions)
and [Anthropic usage/cost guide](https://platform.claude.com/docs/en/manage-claude/usage-cost-api).
