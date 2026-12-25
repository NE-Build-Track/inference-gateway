# The admin API

An HTTP API for an operator's own tools, such as an admin UI. It manages users, keys, balances and prices, and reads
requests, costs and margins. It has its own port, so it can stay private while customers use the public one.

## Open it

Set `GATEWAY_ADMIN_PORT`, for example to `8001`. The gateway must also have `GATEWAY_ACCOUNTING_DB`. The port listens
on `127.0.0.1`; `GATEWAY_ADMIN_HOST` changes that. Keep it off the internet: an admin key can add credit and create keys.

Create the first key from the command line:

```sh
gateway users create Operator --unlimited
gateway keys create USER_ID --name admin --scopes admin
curl http://127.0.0.1:8001/admin/users -H "Authorization: Bearer $ADMIN_KEY"
```

Every request needs a key with the `admin` permission, as `Authorization: Bearer` or `x-api-key`. Without a valid key
the answer is 401, and with a customer's key 403. A browser should never hold this key: put a server between them.
On the public port every one of these paths is a 404.

## Endpoints

`GET /admin/openapi.json` describes every request and every answer, so a typed client can be generated from it. It needs a key
too. Money is always a decimal string, and times are Unix seconds. The customer portal has
[its own endpoints](#for-the-customer-portal), under `/portal`.

| Endpoint | What it does |
| --- | --- |
| `GET`, `POST /admin/users` | [Find users](#find-users), or create one with `name`, and optionally `email`, `billing` and `currency` |
| `GET`, `PATCH /admin/users/{id}` | Read a user, or change `name`, `email`, `disabled` or `billing` |
| `GET /admin/users/{id}/balance` | The balance, what running requests hold, and what is available |
| `GET`, `POST /admin/users/{id}/credits` | List credits, or add one with `amount`, `reason` and `operation_id` |
| `GET`, `POST /admin/users/{id}/keys` | List keys with their `scopes`, or create one with `name`, `scopes` and `expires` |
| `POST /admin/keys/{id}/rotate`, `/revoke` | Replace a key, or end it |
| `GET`, `POST /admin/prices` | List prices, or set a model's price |
| `POST /admin/prices/{version}/retire` | Stop selling the model with this price |
| `GET /admin/requests`, `/admin/requests/{id}` | Requests with their charges, network cost and Builder Core job ID |
| `POST /admin/requests/{id}/adjustments` | Correct a charge with `amount`, `reason` and `operation_id` |
| `POST /admin/requests/{id}/reconcile` | Look up the network cost again |
| `GET /admin/totals` | [Requests, sales, network cost and margin](#totals), for any number of requests |
| `GET /admin/usage`, `/admin/costs`, `/admin/wholesale` | [Reports](../design-docs/accounting.md#reporting-api) |
| `GET /admin/allowance` | [What the gateway may still spend](#the-gateways-allowance) on the network |
| `POST /admin/allowance/additions` | Add to it with `amount` and `operation_id` |
| `GET /admin/runners` | [The runners found](#the-runners-found) for each model |
| `GET /admin/audit` | [The change log](#the-change-log) |

The two Anthropic-shaped reports are here too, at `/v1/organizations/usage_report/messages` and
`/v1/organizations/cost_report`.

- **Money is a decimal string**, such as `"20.00"`. A number is accepted, but a string can't lose digits.
- **A key's secret is in the answer that creates or rotates it**, and can't be read again.
- **`operation_id` makes a retry safe.** Repeating a credit or adjustment changes nothing. Reusing its ID for another
  amount or reason is a 409.
- **A price takes the same fields as in [the catalog](catalog.md)**, plus `model`. A version is one price for good, so
  a used version is a 409.
- **Errors** are `{"error": {"type", "message"}}`: 400 for a bad request, 404 for something that doesn't exist, 409
  for an ID already used, 503 when the payment provider doesn't answer. A message never repeats the value that was sent.

### Find users

`GET /admin/users` lists users by name, 100 at a time or up to `limit=1000`, with the balance of each, what running
requests hold, and what is available. While `has_more` is true, send the last user's `id` as `after` for the next page.

| Parameter | Finds |
| --- | --- |
| `search` | Users with this text in their name or email address, or with exactly this ID |
| `balance_below` | Prepaid users who aren't disabled and have less than this amount |
| `user_ids` | The users with these IDs, up to 1000. Repeat it for each. An ID that nobody has is left out |

### Totals

`GET /admin/totals` adds up everything from `start_time` until `end_time`, or until now. Unlike the reports, it has no limit on the
number of requests, and takes up to 366 days. It answers with a `total` and its parts:

| Parameter | What it does |
| --- | --- |
| `by` | `model`, `user` or `day`. The largest charge comes first, or the newest day. A day starts at the same time of day as `start_time` |
| `limit` | How many parts, 100 unless you say otherwise. `has_more` says whether some are left out. The `total` always has them all |

`charges`, `costs` and `margins` are exact, with one amount for each currency. An amount that isn't known yet can't be added, so
`charge_unknown`, `cost_unknown` and `margin_unknown` count the requests that are left out. A margin covers only the requests whose charge and
cost are both known, in one currency.

### The gateway's allowance

Every customer's request is paid from one allowance, which the gateway takes from its grant. Once it is spent, customers get 503.

`GET /admin/allowance` answers with `granted`, `spent` and `available`, and the provider's `status`: `active`, or for example
`exhausted`. An amount that the provider leaves out is null. **`low` is true** once `available` is no more than `warn_below`, or
the status isn't `active`. Set `warn_below` with `GATEWAY_ALLOWANCE_WARNING_USD`; without it, it is a fifth of
`GATEWAY_ALLOTMENT_USD`. The gateway also looks once a minute, and [logs a shortage](../OPERATIONS.md#the-gateways-allowance).

Add to the allowance from what is left of the grant. This needs no key of Builder Core's:

```sh
curl http://127.0.0.1:8001/admin/allowance/additions -H "Authorization: Bearer $ADMIN_KEY" \
  -H "Content-Type: application/json" -d '{"amount": "20", "operation_id": "march-1"}'
```

| Answer | What it means | What to do |
| --- | --- | --- |
| 200 | The amount is added, and is in the change log | Nothing |
| 400 | The amount isn't valid, or the provider refused it, most often because the grant has too little left | Add to the grant first |
| 409 | This `operation_id` was used for another amount | Look at the allowance before you try again |
| 503 | Nobody can say yet, or the change log couldn't be written | Wait two minutes, then send the same call with the same `operation_id` |

**The same `operation_id` never adds twice**, so use a new one only for a new amount of money. There is no way here to take money
back. Leave `GATEWAY_ALLOTMENT_USD` as it is: it is only the first amount.

### The runners found

`GET /admin/runners` lists every model that the gateway routes, with the runners that discovery found for its app: the
`orchestrator`, the `endpoints` it serves for this model, its `capacity` and how much is `free`, and its price in USD for one
`unit`. A runner without `endpoints` runs the app but doesn't offer the model, so it gets no requests. A model without
runners can't be used now. While `fresh` is false, the list is too old, and the gateway refuses requests until discovery answers again.

### A user's email address

An address is optional, and belongs to one user: giving it to a second one is a 409. It is kept in lower case, and must be plain
ASCII. **Whoever reads mail at that address can sign in to the customer portal as this user**, so check a change before you make
it. Send `"email": null` to remove an address.

## For the customer portal

These endpoints are for the server behind a customer portal, which is open to the internet. They take a key with the `portal`
permission. That key opens neither `/admin` nor Builder Core's API, and it calls a model only [for a customer](#call-a-model-for-a-customer).

```sh
gateway keys create USER_ID --name portal --scopes portal
```

| Endpoint | What it does |
| --- | --- |
| `POST /portal/users/find` | Finds one user by exact `email`, sent in the body |
| `GET /portal/users/{id}` | That user's name, address, billing and currency |
| `GET /portal/users/{id}/balance`, `/credits` | Their balance, and the money added to it |
| `GET /portal/users/{id}/totals` | What they used and were charged, by `model` or `day`, as [the totals](#totals) do without the network's costs |
| `GET /portal/users/{id}/requests`, `/usage`, `/costs` | Their requests and charges, with the [reports' parameters](../design-docs/accounting.md#reporting-api) |
| `GET`, `POST /portal/users/{id}/keys` | Lists their keys, or creates one with `name`, `scopes` and `expires` |
| `POST /portal/users/{id}/keys/{key_id}/rotate`, `/revoke` | Replaces a key of theirs, or ends it |
| `GET /portal/prices` | The prices now for sale |
| `GET /portal/models` | Each model for sale, and the endpoints it can be used on now, such as `chat_completions` or `speech`. The list is empty while no runner serves the model |

- **A disabled user is a 404** everywhere here, so disabling someone ends their use of the portal too.
- **Keys** can have only the `inference` and `reports` permissions. A user's key with any other permission isn't listed, and can't
  be replaced or ended here. A user can have 50 working keys.
- **Left out:** what the network charged, margins, the reasons staff gave for credits and corrections, and any list of users.

**Keep this key as safe as an admin key.** A thief who also knows a customer's address or user ID could read that customer's usage
and replace their keys. With the user ID, they could also spend that customer's balance. So the private port must stay private, and only the portal's server may hold the key.

### Call a model for a customer

On the public port, the portal's key can call a model for one customer. It names them by user ID in a header:

```sh
curl https://api.example.com/v1/chat/completions -H "Authorization: Bearer $PORTAL_KEY" -H "X-Gateway-Customer: $USER_ID" \
  -H "Content-Type: application/json" -d '{"model": "qwen3.8-27b", "messages": [{"role": "user", "content": "Hello"}]}'
```

- **The customer pays**, from their own balance, and the request is in their usage. Its `key_id` is the portal's key.
- It works on every endpoint that calls or lists models. Without the header, the portal's key is refused with a 403.
- **No other key may send the header.** A customer's key gets a 403 even for its owner, and so does an `admin` key. An unknown or disabled user is a 404.

## Builder Core's API

With the Livepeer backend, the port also serves the API of the embedded [Builder Core](../design-docs/livepeer.md)
under `/builder`: its jobs, runners, network costs, sessions, keys and allocations. For example,
`GET /builder/v1/costs/summary`. Its own documentation describes each endpoint.

It has its own keys, separate from the gateway's: each API refuses the other's. Create the first one while the gateway
runs. The command prints it once, and works only until an admin key exists:

```sh
docker compose exec gateway lpb bootstrap-admin
```

**That key's lists are empty**, because Builder Core lists only the jobs, costs and sessions of the key's own tenant, and
this key belongs to the tenant `default`. Use it once, to make a key for the tenant and actor that pay for the gateway's
jobs. They are `GATEWAY_TENANT_ID` and `GATEWAY_ACTOR_ID` in the gateway's settings:

```sh
curl http://127.0.0.1:8001/builder/v1/keys -H "Authorization: Bearer $FIRST_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "tenant_admin", "tenant_id": "TENANT_ID", "actor_id": "shared-application", "label": "admin-ui", "operation_ref": "admin-ui-1"}'
```

The answer's `token` is the key for the admin UI.
For a key that can't change anything, use the kind `auditor`.

**Tenants, grants and the wallet need more.** Builder Core serves those routes only when `LPB_BATTERIES_GRANTS_TOKEN` is
set, and the token must be allowed to manage grants and, for the wallet, to read the escrow. The Compose stack sets no
such token, and the `grant-desk` credential it creates isn't allowed enough. Until then they answer 404.

A request's `job_id` from `/admin/requests` is the ID to use in `/builder/v1/jobs/{job_id}`.

These stay closed, and answer 404 or 405:

| Closed | Why |
| --- | --- |
| Starting a job or session, and calling a session's app | It would spend money that no customer is charged for |
| `POST /v1/jobs/{job_id}/usage` | The gateway reports usage itself |
| `GET /v1/jobs/{job_id}/result` | It returns what a model answered |
| Health, schema and documentation pages | They answer without a key |

Take care with the allocation of the gateway's own actor, which `GATEWAY_ACTOR_ID` names (`shared-application` by
default). Every customer's request is paid from it, so disabling or revoking it stops them all.

Calls under `/builder` aren't in the gateway's change log. Builder Core writes its own log lines for them. So
[add to the allowance](#the-gateways-allowance) through `/admin`, not here.

## The change log

Every change made through this API or the `gateway` command is recorded in the same transaction as the change. A
record has the time, the `actor`, the `action`, its `target`, and a few details such as an amount. The actor is the ID
of the key that was used, or `cli`. Secrets, users' names and addresses, and reasons are left out, though a record does say that an
address changed. A repeated operation that changed nothing isn't recorded. Records can't be edited or deleted.

An addition to the allowance happens at the payment provider, so it can't share a transaction. It is recorded right after, and
the call succeeds only once both are done.

**When several people share one key**, as behind a staff website, send the person's email address with each change, in the
`X-Staff-Email` header. It is saved as `staff`. The gateway can't check it: it trusts whoever holds the admin key.

Records come newest first, 100 at a time or up to `limit=1000`. For the next page, send the last record's `id` as `before`.
