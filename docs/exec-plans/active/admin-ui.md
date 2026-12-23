# An admin web page

Status: proposed on 23 December 2026. Nothing is built. The [questions](#questions-for-the-owner) need the owner's answers first.

An operator manages users, keys, balances and prices with `curl` or the `gateway` command. This plan gives staff a web page for
the same work. It also builds the base for [customers' card payments](card-payments.md).

## Recommendation

Build one small web service, the **portal**, in this repository, with its own package and image. Staff use it first, and customers
later. It is separate from the gateway because it serves browsers, holds sign-in sessions, and may restart without
stopping inference.

```text
staff browser ──> portal ──> gateway private port: /admin/...    (users, keys, balances, prices, reports)
                         └─> gateway private port: /builder/...  (jobs, runners, network costs, allowance)
```

- **The portal's server holds the gateway key and the Builder Core key.** The browser gets only a session cookie.
- **The portal has no copy of users, balances or prices.** It asks the gateway each time, so the two can't disagree.
- **Pages are made on the server**, in Python as the gateway is, with little JavaScript. There is no second language or build to maintain.

## Pages

| Page | What staff do there | Calls | Release |
| --- | --- | --- | --- |
| Overview | See requests, sales, network cost, margin, and the allowance left | `/admin/usage`, `/costs`, `/wholesale`, `/builder/v1/allowance` | 1 |
| Users | Find, create, rename or disable a user; change how they are billed | `/admin/users` | 1 |
| One user | See the balance, add credit, and create, rotate or revoke keys. A key's secret shows once | `/admin/users/{id}/...`, `/admin/keys/{id}/...` | 1 |
| Requests | Find a request; see its charge, network cost and job; correct a charge | `/admin/requests/...` | 1 |
| Prices | Set or retire a model's price, and compare it with its network cost | `/admin/prices`, `/admin/wholesale` | 1 |
| Change log | See who changed what | `/admin/audit` | 1 |
| Runners | See which runners are found, their models and capacity | `/builder/v1/...` | 2 |
| Allowance | Add to what the gateway may spend | `/builder/v1/clearinghouse/...` | 2 |

Actions that move money or stop service show what will change and ask for confirmation: credits, corrections, prices, disabling a user, revoking a key.

## What the gateway must add first

| Gap today | Change |
| --- | --- |
| The change log names the key, and all staff would share the portal's key | A header with the staff member's ID, saved with each change. The log shows both |
| `/admin/users` returns every user, with no search | Search by name, and pages |
| Balances are read one user at a time | Balances in the list of users, so staff can find those running low |
| `/builder` calls aren't in the change log | The portal writes its own log line for each |

## Security

- Staff sign in through the identity provider you already use. The portal stores no passwords.
- The portal listens on a private address, as the admin port does. Only the later customer pages are public.
- Each form carries a token against cross-site requests. Cookies are `Secure`, `HttpOnly` and `SameSite`.
- Neither key, nor any customer's key, is logged or put into a page's address.

## Work

1. Add the four gateway changes, with tests.
2. Build the portal with sign-in and read-only pages.
3. Add the pages that change things, each with a confirmation.
4. Run it in the Compose stack, off by default, and document it.
5. Add the runner and allowance pages.

## Acceptance

- A person who hasn't signed in, or isn't on the staff list, sees nothing.
- No page, response or log contains the gateway's or Builder Core's key.
- Each change made in the portal is in the change log with the staff member's ID.
- Sending a form twice adds a credit once.
- The gateway keeps serving customers while the portal is stopped.
- The tests run the portal against a real gateway with the fake backend.

## Questions for the owner

| Question | Recommendation |
| --- | --- |
| 1. Who will use it, and how do they sign in? | GitHub or Google sign-in, with a list of allowed people |
| 2. Do all staff have the same rights? | Two roles: read-only, and full |
| 3. Is one portal for staff and customers right? | Yes, one service, but on two addresses, with the staff one private |
| 4. In this repository, or its own? | This one, so that a change to the admin API and its page is one PR |
| 5. Are the release 1 pages the right ones? | Yes; runners and the allowance can wait |
