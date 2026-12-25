# Initial design decisions

Recorded 2026-10-25. User requirements: two compatible interfaces, a pluggable fake
backend, text, streaming, tool calls, and room for additional endpoints.

## One generation context, explicit boundaries

The architecture applies Evans's Bounded Context and Anticorruption Layer ideas:
one local generation vocabulary, translated at external protocol boundaries. There
is no persistent identity or transactional invariant that warrants aggregates or
repositories. This keeps the model small; translating two protocols is the accepted
maintenance cost. Revisit the context boundaries if routing, account policy, or billing
acquires distinct rules and ownership.

> The gateway now stores users, keys, prices and charges; see [accounting](accounting.md).

## Pure dependency injection

The service receives a backend through its constructor. `create_app` is the composition
root and receives configuration values or loads them at startup. A `Protocol` expresses
the replaceable behavior; unit tests need no container. Strict typing and composition
exercises catch wiring errors. Reconsider a container if several entry points share a
large graph or request-scoped resources require substantial cleanup orchestration.

The scaffold is one application distribution with an import-isolated core. A separate
library distribution adds release overhead before there is an external consumer.
Split packaging when reuse requires independent versioning; preserve the public port.

## Request/reply with incremental translation

Hohpe and Woolf's Remote Procedure Invocation fits callers waiting for a generation.
Message Translator describes the protocol conversion, and Correlation Identifier
informs request tracing. These ideas do not require a broker. SSE preserves output
order within one request and passes backpressure through awaited sends.

A broker would add latency and operational state without improving this synchronous
path. Revisit messaging for durable jobs or asynchronous workflows, with explicit
retry, deduplication, and failure recovery requirements.

## Stateless operation and bounded generation time

> Still true of conversations. Accounting has had its own database since; see [accounting](accounting.md).

Following the data-system guidance, no storage is introduced without a durability
requirement. Clients own conversation history; request IDs are diagnostic, not an
exactly-once guarantee. There are no automatic retries: a future paid upstream call
can have an unknown outcome after a timeout. The default deadline is an operational
starting value, not a measured latency SLO. Load, throughput, and retention requirements
have not been supplied.

Deadlines use a monotonic clock. Wall time is used only for the OpenAI response timestamp.
No output is replayed after failure. Add persistence when a defined feature requires it,
and specify its consistency and recovery guarantees then.

## Agent-oriented feedback

The harness approach is implemented through a short repository map, linked local
contracts, architecture tests, strict typing, repeatable setup, CI, request correlation,
and execution records. Errors in mechanical checks point to the relevant boundary.
This introduces maintenance work for docs and checks; it makes future changes reviewable
without reconstructing decisions from chat. A full observability stack and scheduled
cleanup agents remain deferred until their operating needs are defined.

## Extended generation contracts before backend enablement

The gateway and fake define seven feature groups before Livepeer adapter enablement. Domain
values distinguish reasoning, citations, media and hosted results from client function calls.
Only client tool blocks may overlap; keyed assembly preserves their identities and arguments.
Native protocol representations are used where available; explicit gateway extensions cover
missing equivalents. This avoids inventing provider parity or losing information in translation.

Structured final output uses a small, validated JSON Schema subset rather than accepting arbitrary
keywords the fake cannot honor. The fake demonstrates wire behavior using synthetic fixtures;
it cannot prove model behavior, grounding, hosted execution or sampling effects. Extend the subset
when a concrete client needs it and tests establish generation and validation behavior.

Livepeer checks extended requests/history against per-route capabilities before dispatch.
Runner probes record observed, unsupported-response, inconclusive and operational outcomes
separately. Probe success does not automatically enable production capabilities. See the
[extended contract](../product-specs/extended-generation.md) and
[capability gaps](../exec-plans/livepeer-capability-gaps.md).


## Livepeer capability opt-in and response evidence

A route declares `structured_output`, `reasoning`, `stop` or `parallel_tools`; the default is
empty. The adapter independently rejects unsupported controls and signed reasoning history even
on enabled routes. An on/off thinking switch must not silently stand in for a token budget or
effort level. Empty Anthropic signatures identify the absence of a provider signature; no signature
is fabricated. Revisit when the runner supplies an explicit compatible control/signature contract.

The stop filter withholds possible marker prefixes and strips matched markers while the adapter
continues reading bounded runner output for actual usage/termination. It reports a stop sequence
only from observed text or matching runner metadata. It never subtracts guessed token usage.
Parallel opt-in streams independently identified calls; the old sequential normalization remains
for existing callers. Model tool selection is separate from transport support for interleaving.

The initial live matrix and follow-up are both retained rather than replacing failed evidence with
a clean report. Temporary acceptance servers use separate durable engine databases, and sanitized
reports are written to the host after every case. The accepted image can be enabled locally after
SDK, lifecycle and live checks; deployment is not equivalent to broad provider parity.


## Model metadata and stateless Responses

> `store: true` is now sent as `false` instead of rejected; see
> [pass-through by default](#pass-through-by-default). The other refusals stand.

Model identity comes only from runner JSON metadata `model_name`, matching the approved route name
and upstream model field. App identity remains the network application. The gateway embeds an
explicit model-filtering selection policy and chooses a compatible app before paid dispatch; it
does not modify Builder Core or introduce cross-app paid retries. Empty filtered selections raise
NoCapacity rather than returning an empty sequence to the pinned engine's attempt loop.

Responses is a stateless protocol adapter over generation, with an optional native Responses
runner transport. Storage, background jobs and previous-response references are rejected rather
than treated as ordinary generation. Native output is validated before successful termination and
uses the same usage recording/settlement path. Revisit with an explicit storage/lifecycle contract
if a client needs stored Responses, or with structured capability metadata if runners sharing a
model/app pair have different endpoint support.


## Native protocol forwarding as the preferred direction

> Built, and the default since 17 December 2026; see [pass-through by default](#pass-through-by-default).

Accepted 2026-10-27. Support vLLM, Ollama and SGLang as the LLM runtime families,
qualified by exact deployment and endpoint evidence. Prefer native forwarding over
normalizing every supported backend request through `Generate`. Keep auth, model/endpoint
selection, transport limits, payment and bounded usage observation in the gateway; let the
backend own generation schemas and extensions. Translation and gateway-enforced validation
remain explicit modes. Current runtime behavior is unchanged until the new mode is built.

Versioned metadata describes identity and protocol/usage profiles, not arbitrary executable
routing logic or self-certified trust. Keep livepeer-node inference-agnostic. The
[native inference design](native-inference-routing.md) supersedes the assumption that all
future inference must pass through the normalized generation contract, but does not remove
existing compatibility guarantees or authorize silent accounting/storage changes.

## System One and per-SDK model lists

Accepted 1 November 2026. Serve decision models by forwarding `POST /v1/systemone` natively, since
they generate no text and nothing can translate them to chat.

Accepted 2 November 2026. Admit `images` only when each entry carries the image itself, because SGLang
opens local paths and SGLang and vLLM fetch URLs. Accept both inline forms, a `data:` string and bare
base64, and leave the choice to the client: backends disagree about which they take, and Ollama takes
only the bare form. One rule then covers every backend, with no per-backend logic in the gateway. Check
that the bytes are an image, because llama.cpp passes audio sent through `images` to a model that can
hear it.

Keep refusing `audio`, `videos`, `files` and `assets`. SGLang, Ollama and llama.cpp answer as if
`audio` were absent, so a customer would pay for a decision that never heard it, and no check on the
request can tell. Revisit with a per-route setting once a deployment has proved its model uses them.

Do not limit System One to one runtime. The earlier rule that only SGLang serves it was wrong: all four
tested backends do.

Choose each `GET /v1/models` response from request headers, because all three SDKs call the same
path and parse different formats. A model appears only if it serves every endpoint the caller's SDK
can reach, which keeps a decision model away from chat clients and the reverse. For OpenAI this
means both chat and Responses, so a chat-only native model is callable but unlisted. Revisit if
chat-only runners become a supported target; the alternative is to list them and accept a 400 for
Responses clients. `X-TypeSafe-SDK` is an SDK detail rather than a protocol field. If TypeSafe
renames it, that SDK receives the OpenAI format and fails loudly, so it never shows a wrong model.

## Runner contract v1 (withdrawn)

> Withdrawn on 17 December 2026; see [below](#the-live-runner-standard-removed).

Accepted 5 November 2026. Read runners only through the [live runner standard](https://github.com/NE-Build-Track/live-runner-standard),
runner contract v1, with no compatibility for this repository's earlier `inference_contract`
metadata. The standard is the network's shared contract between runners and gateways; a gateway
format of our own would make every runner speak it. Runners and the gateway move together.

Use the standard's Python library for envelopes, selection, request schemas and answer rules,
rather than reimplementing them, and pin both it and a registry release by commit. Keep it behind
`backends/`, like Builder Core, so the HTTP layer reaches schema checks through the native port.

Route by capability and envelope model name. App IDs no longer separate models, so two routes for
one model must differ by capability.

Require a passing conformance report with every approval, at the user's choice. Reports aren't
signed, so an approval records the operator's acceptance of the evidence, not a proof. Revisit when
the standard settles on continuous checks or attested evidence. Keep approvals in a file the gateway
re-reads, because the standard requires reloading without a restart and a report doesn't fit an
environment variable.

Validated routes admit `candidate` runners without approval, as before v1 they admitted any runner
on an allowlisted orchestrator; `private` runners need one. Native routes need one for every runner.

Follow each entry as written, including System One's closed request schema: `stream: false` and
unknown top-level fields now fail before payment. Revisit by proposing a new major of the entry, not
by loosening the gateway.

Keep `runner_id` in bundle envelopes while the pinned node doesn't report runner IDs in discovery.
Don't select runners whose envelope moves an entry's path or method, because Builder Core sends one
path per job and couldn't fail over between paths.

## One engine actor, allotted by the gateway

On 18 November 2026 Builder Core removed its shared allocation: each actor is paid from its own
allocation, and no setting holds a payment key (its D82). Run every job as one engine actor and allot
that one, rather than allot an allocation for each gateway user. The gateway already ran every job
as one server-controlled actor, and it keeps identity, prices and charges per key in its own ledger,
so an allocation per user would enforce nothing the ledger doesn't and would spread one grant over
many small balances. Revisit if a user's network spend must be capped by the signer rather than by
the gateway.

Allot from the gateway at startup, because allotment is an admin command, the engine's CLI has none,
and an embedded engine serves no REST. Make the amount part of the command's reference, so a restart
is answered from the engine's record and a changed amount finds the actor allotted; neither moves
money twice. Refuse to start when the allotment fails, since every job would fail `not_provisioned`.

## The live runner standard, removed

Decided 17 December 2026 by the owner. The standard was adopted on 5 November before it was finished
and vetted, and a month later no chat runner on the network published it: the one Qwen runner still
declared `inference_contract: 1`, so the gateway had no model to serve. Remove the standard's library
and registry completely and read the `inference_contract: 1` format again, and only that one: reading
both would keep the unvetted standard in the code. A runner in the new format is ignored.

Route by the runner's `app` and `model_name` again. Keep everything built since v0.2.3 that doesn't
depend on the standard.

Don't bring back approvals per runner. Trust is in the orchestrator allowlist, and the runner's
metadata says which endpoints it serves. The cost is that nothing proves the declaration before a
request is paid for, and an operator can refuse an orchestrator but not one of its runners.

Going back also gives up the request-schema check before payment. Add checks of our own only where
live use shows requests being paid for and refused.

## Realtime sessions and the catalog file

> Prices have moved since: the file sets only a model's first, and the database decides after that; see
> [below](#two-ports-prepaid-balances-and-prices-in-the-database).

Decided 17 December 2026 by the owner, from [the plan](../exec-plans/completed/realtime.md).

Relay OpenAI's Realtime protocol rather than model it: what differs between runners is how a socket is opened, so that
is configuration, and no code names a runner. Don't read it from discovery, where the one runner that offers it has a
format of its own. Reserve the runner before accepting the socket, so a failure has a status and a reason.

Charge by the minute first. The runner doesn't say which tokens were audio, and the cost is the time it is held. A
session lost to a gateway crash is free; save the time as it passes if that comes to matter.

Hold back MCP tools by default, since they hand a customer's credentials to an independent operator. Limit sessions by
customer in the gateway, the only place that knows them.

Put models and prices in one file read at startup. They were an environment variable and a command, kept in step by
hand. The file is the source and the ledger keeps every version, so a charge can always be explained.

## Pass-through by default

Decided 17 December 2026 by the owner. The first version, on 25 October, translated every SDK's message
into one internal form and then into OpenAI chat, because that was all a runner could be assumed to
speak. Native forwarding was added on 27 October and preferred, but left opt-in to keep existing behavior.
Runners now serve all three APIs themselves, and translation refuses every field it hasn't been taught.
So a route forwards the client's message unless it sets `"mode":"validated"`, which stays for runners that
speak only OpenAI chat. Settings that shape a translated request stop the gateway on a pass-through route,
so an upgrade can't silently drop them.

Change the SDK's behavior in two places, on purpose, each with a flag that defaults to on:

- Ask for usage on every streamed chat, and hide it from a client that didn't ask. Charges need it.
  Refusing such requests, as before, broke ordinary SDK code.
- Send `store: false` whatever the client asks, because runners shouldn't keep customers' conversations.
  Refuse what depends on storage rather than answer without it.

Edit the one field in the client's JSON text instead of writing the JSON again, so numbers, escapes and
unknown fields can't change. Early disconnects were first left
uncharged. On 23 December 2026 the owner decided to [charge them](../product-specs/sdk-alterations.md#a-client-that-leaves-early):
the gateway asks chat runners for running totals and charges the last one it read. It never estimates tokens, so what a
runner doesn't report stays free. Its flag is for the whole gateway; make it a route setting if one runner refuses the field.

## Two ports, prepaid balances, and prices in the database

Decided 22 December 2026 by the owner, from [the plan](../exec-plans/active/public-and-admin-apis.md).

Give customers and operators a port each, in one process. The public one serves only what the SDKs call. The private one is
an app of its own that the public app never mounts, so a mistake in a path or a proxy can't expose it. Keep Builder Core
embedded, because a separate server would add a network hop to every request, and serve its own API on the private port
rather than write its features again. Serve its routes from an allow-list: some spend money that no customer is charged
for, and an upgrade can add more.

Let customers prepay, and hold a fixed amount for each running request, because its cost isn't known until it ends.
A larger hold means less overspending, but fewer requests at once on a small balance. A price may hold nothing, for an
operator who accepts the risk. End a realtime session whose balance can't be checked rather than let it run unpaid.

Keep prices in the database, so an admin UI can change them without a restart; the catalog file sets only the first.
There is no minimum charge: show the margin, and leave the rates to the operator.

Take card payments outside the gateway. The server behind the payment page adds credit through the admin API, so the
gateway holds no payment provider's secrets.

## On-chain discovery beside the static list

Decided 23 December 2026 by the owner. Let an operator find orchestrators on chain as well as list their own. Run
`livepeer-onchain-discovery` as one more source of node's discovery, which already merges sources, so the gateway needs no
code and still reads one address. Keep it optional, because it needs an RPC address. Keep the static list, which serves when
the chain can't be read.

Leave `GATEWAY_APPROVED_ORCHESTRATORS` empty: being registered on chain is enough for now. Revisit when an orchestrator has to
be banned; the setting only names who may serve, so banning one may deserve a list of its own.

## Every database starts empty

On 22 December 2026 Builder Core made its schema one first migration, `0100`, for an empty database (its
D90). The accounting database does the same: one script makes the whole schema, number 5, and the steps from
schemas 1 to 4 are gone. A database with another number is refused and left as it is.

Nothing is in production, so no record of an earlier release has to be read. A later schema change needs a
number of its own and a step from 5 to it, tested on a database with data. Schema 6 added prepaid
balances, schema 7 the change log, schema 8 speech, schema 9 images,
and schema 10 users' email addresses.

## The customer portal has its own endpoints and permission

Decided 23 December 2026. The customer portal is open to the internet, so an admin key there would hand a thief everything. It gets
a key with a permission of its own, `portal`, which opens only the endpoints under `/portal`. Each names one customer and does what that customer could do. The alternative was to
open parts of `/admin` to the key, but then every new admin endpoint would need someone to remember to close it.

## Endpoints without runners are tested on mocks

Agreed with the owner on 23 December 2026. Build the remaining SDK endpoints before runners for them appear, and test them on
[mock runners](../../live-runner/mock/README.md) rather than on the live network. Hold the mocks to OpenAI's own SDK types, and pass the
requests through livepeer/node, so that only the model and the payment are missing. Say in each endpoint's document that no
paid check has run. Revisit each when a runner appears.

## Images are charged by the image

Decided 23 December 2026. Open image models report no token usage, so charge one price for each image that arrives, whatever its size,
and never for more than the client asked for. Hold the price of all of them, because it is known before the request starts.
Charge nothing for a client that leaves first, as for a transcript: nothing has arrived. Refuse streams, which no runner on the network
offers. Revisit when customers need prices by size, or when clients leave early often enough to cost the operator.

## Transcripts in text and subtitles are made by the gateway

Agreed with the owner on 23 December 2026. The network's Whisper runner reports a recording's length only in JSON. Ask it for JSON
whatever the client wants, charge from that, and write `text`, `srt` and `vtt` here, rather than refuse them or measure audio
files in the gateway. Read an upload's form strictly and forward its bytes, so that the gateway can't charge for one model while
the runner reads another. Keep the 8 MiB limit, which is Builder Core's.

## Speech is charged by its text

Decided 23 December 2026. The network's speech runner reports no usage, so the gateway counts the characters it was sent,
as OpenAI does for `tts-1`. Hold the exact charge, because it is known before the request starts. Charge the whole text once audio
arrives, even if the client then leaves: the runner has all of it, and doesn't say how much it has spoken. Charge nothing for
audio that breaks off. Refuse `stream_format: "sse"`, which the runner ignores. Revisit when a runner supports it.

## Moderation is charged by the character, and counting tokens is free

Decided 23 December 2026. A moderation answer reports no usage. The gateway already sells speech by characters it counts itself, so
moderation uses the same price and needs no new unit. That covers text only, so images are refused. A price of 0 makes it free, as at OpenAI.
OpenAI and Anthropic count tokens for free, so the gateway does too, although the operator pays the runner. Revisit if customers
ask to moderate images, or if free counting costs the operator too much.

## Other projects' images come from their publishers

Agreed with the owner on 23 December 2026. Compose used to build livepeer/node and Clearinghouse from pinned commits, and the release
plan published those builds under our names. Both projects publish images of the same commits, for more platforms, so Compose pulls theirs, pinned by
digest. This project publishes only the gateway and `livepeer-onchain-discovery`, which nobody else publishes. If a needed commit has no
upstream image, build it for a test, but don't release on it.
