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

`GET /admin/openapi.json` describes the request bodies. It needs a key too.

| Endpoint | What it does |
| --- | --- |
| `GET`, `POST /admin/users` | List users, or create one with `name`, and optionally `billing` and `currency` |
| `GET`, `PATCH /admin/users/{id}` | Read a user, or change `name`, `disabled` or `billing` |
| `GET /admin/users/{id}/balance` | The balance, what running requests hold, and what is available |
| `GET`, `POST /admin/users/{id}/credits` | List credits, or add one with `amount`, `reason` and `operation_id` |
| `GET`, `POST /admin/users/{id}/keys` | List keys, or create one with `name`, `scopes` and `expires` |
| `POST /admin/keys/{id}/rotate`, `/revoke` | Replace a key, or end it |
| `GET`, `POST /admin/prices` | List prices, or set a model's price |
| `POST /admin/prices/{version}/retire` | Stop selling the model with this price |
| `GET /admin/requests`, `/admin/requests/{id}` | Requests with their charges, network cost and Builder Core job ID |
| `POST /admin/requests/{id}/adjustments` | Correct a charge with `amount`, `reason` and `operation_id` |
| `POST /admin/requests/{id}/reconcile` | Look up the network cost again |
| `GET /admin/usage`, `/admin/costs`, `/admin/wholesale` | [Reports](../design-docs/accounting.md#reporting-api) |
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
  for an ID already used. A message never repeats the value that was sent.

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

The answer's `token` is the key for the admin UI. It also reads the allowance that is left, at `/builder/v1/allowance`.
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

### Add to the gateway's allowance

When the gateway's own allocation runs low, customers get 503. Add to it from what is left of the grant, with the key made
above:

```sh
curl http://127.0.0.1:8001/builder/v1/clearinghouse/actors/shared-application/allocation/top-up \
  -H "Authorization: Bearer $BUILDER_KEY" -H "Content-Type: application/json" \
  -d '{"amount": {"amount": "5", "currency": "USD"}, "operation_ref": "top-up-1"}'
```

Repeating an `operation_ref` adds the money once. Leave `GATEWAY_ALLOTMENT_USD` as it is: it is only the first amount.

Take care with the allocation of the gateway's own actor, which `GATEWAY_ACTOR_ID` names (`shared-application` by
default). Every customer's request is paid from it, so disabling or revoking it stops them all.

These calls aren't in the gateway's change log. Builder Core writes its own log lines for them.

## The change log

Every change made through this API or the `gateway` command is recorded in the same transaction as the change. A
record has the time, the `actor`, the `action`, its `target`, and a few details such as an amount. The actor is the ID
of the key that was used, or `cli`. Secrets, users' names and reasons are left out. A repeated operation that changed
nothing isn't recorded. Records can't be edited or deleted.

Records come newest first, 100 at a time or up to `limit=1000`. For the next page, send the last record's `id` as `before`.
