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

## The change log

Every change made through this API or the `gateway` command is recorded in the same transaction as the change. A
record has the time, the `actor`, the `action`, its `target`, and a few details such as an amount. The actor is the ID
of the key that was used, or `cli`. Secrets, users' names and reasons are left out. A repeated operation that changed
nothing isn't recorded. Records can't be edited or deleted.

Records come newest first, 100 at a time or up to `limit=1000`. For the next page, send the last record's `id` as `before`.
