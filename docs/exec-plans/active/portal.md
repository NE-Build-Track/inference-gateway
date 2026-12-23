# The portal: web pages for staff and customers

Status: planned. The owner agreed to the main choices on 23 December 2026, listed [below](#agreed-with-the-owner). Nothing is built.

Staff manage users, keys, balances and prices with `curl` or the `gateway` command, and customers can see nothing for themselves. The portal
gives both of them web pages. Paying by card comes later, in [its own plan](card-payments.md).

## Agreed with the owner

- One portal, run as two containers from one image: a private one for staff and a public one for customers.
- People sign in with a code sent to their email through [Resend](https://resend.com). GitHub and Google sign-in are optional, and come later.
- Only people on a list may sign in as staff.
- Customers join by invitation only.
- Customer pages don't wait for card payments. Until those exist, staff add credit.

## Where it runs

```text
INTERNET
  customers' SDKs ──https──> your proxy ──> gateway :8000          public API, unchanged
  customers' browsers ─────> your proxy ──> portal-customer :8003 ──> gateway :8001

PRIVATE (VPN or SSH tunnel)
  staff browser ───────────> portal-staff :8002 ──> gateway :8001  admin API and /builder

Both portals ──https──> Resend, or the address in RESEND_API_URL
```

- Both containers join the gateway's Compose network, behind a profile that is off by default. The gateway's admin port stays private.
- `portal-staff` listens on the host's loopback address. `portal-customer` does too, and your proxy gives it HTTPS and a public name.
- If the portal or Resend stops, customers' API requests keep working, and the `gateway` command still does everything.
- The code lives in this repository, with its own package and image. Pages are made on the server, in Python, with little JavaScript.

| | `portal-staff` | `portal-customer` |
| --- | --- | --- |
| Gateway key | `admin` | A new, limited permission |
| Builder Core key | Yes, from release 2 | No |
| Who may sign in | Addresses in `PORTAL_STAFF_EMAILS` | Users with that email in the gateway |
| Its own data | Sessions and codes | Sessions and codes |

The two share nothing but the image. Users and balances stay in the gateway, so the pages can't disagree with it.

## Signing in by email

1. A person types their email address. The page always says "if this address has an account, we sent a code".
2. For a known address, the portal sends a six-digit code through Resend.
3. The person types the code in the same browser, and is signed in: staff for 12 hours, customers for 7 days.

| Rule | Why |
| --- | --- |
| A code works once, for 10 minutes, for 5 tries, and only in the browser that asked. A new code ends the old one | Guessing or stealing one is hard |
| At most 5 codes an hour for one address, and a limit for each IP address | Nobody can flood a person's inbox or your Resend account |
| Codes and session tokens are stored as hashes, and never logged | A copied database signs nobody in |
| Emails go only to addresses that are already known | The form can't be used to send mail to strangers |
| Disabling a user, or removing a staff address, ends their sessions at the next page | Access stops at once |

Whoever can read a person's email can sign in as them. That is normal for this method, but it makes staff mailboxes important: they should have two-step sign-in.

**Settings:** `RESEND_API_KEY`, `RESEND_API_URL` for your own base URL, and `PORTAL_EMAIL_FROM`, a sender that your Resend account may use. The
SDK's address can be changed; this was tried with its version 2.61.1. The key is a secret and stays in `.env`.

## Inviting a customer

1. Staff enter a name, an email address and, if they like, a first credit.
2. The portal creates the gateway user and sends the invitation, with a link to the customer site.
3. The customer signs in with a code, like anyone else. There is no password to choose.

The link holds no secret, so it can't be stolen or expire. Staff can send it again. To withdraw it, they disable the user.

## Staff pages

| Page | What staff do there | Release |
| --- | --- | --- |
| Overview | See requests, sales, network cost and margin | 1 |
| Users | Invite, find, rename or disable a user; see who is running low | 1 |
| One user | See the balance, add credit, and create, rotate or revoke keys. A key's secret shows once | 1 |
| Requests | Find a request, see its charge and network cost, and correct a charge | 1 |
| Prices | Set or retire a model's price | 1 |
| Change log | See who changed what | 1 |
| Runners, allowance | See the runners found; see and add to what the gateway may spend | 2 |

Anything that moves money or stops service shows what will change and asks for confirmation.

## Customer pages

| Page | What it shows |
| --- | --- |
| Home | The balance, what running requests hold, and how to connect an SDK |
| Keys | Create, rotate or revoke their own keys |
| Usage | Their requests and charges, by day and model |
| Models | What is for sale, and its price |

Customers never see network costs, margins or other customers. To add credit they contact you, until card payments exist.

## What the gateway must add first

| Gap today | Change |
| --- | --- |
| A user has only a name | An optional `email`, unique, which the change log leaves out |
| The public container would need an `admin` key | A `portal` permission: look up one user by exact email; read that user's balance, credits and usage; manage keys that can't be `admin`. No list of users, credit, prices, corrections or network costs |
| The change log names the key, and staff would share one | A header with the staff member's address, saved with each change |
| `/admin/users` returns everyone, without balances | Search, pages and balances |

A stolen `portal` key could still read or replace the keys of a customer whose email or user ID the thief knows. So the gateway's
admin port stays private, and only `portal-customer` holds that key.

## Work, as stacked PRs

1. The four gateway changes, with a database migration.
2. The portal's base: the image, email sign-in, sessions, and tests with a fake Resend.
3. Staff pages.
4. Customer pages and invitations.
5. Compose services, documentation, and a trial with your Resend key.

## Acceptance

- Nobody sees a page without signing in, and an unknown address gets the same answer as a known one.
- A used, old, replaced or wrongly guessed code fails, and so does a code from another browser.
- One customer can't reach another's balance, usage or keys, even by changing an address in the browser.
- No page, email or log holds the gateway's, Builder Core's or Resend's key. A customer's new API key shows once, and is never emailed.
- The `portal` permission can't add credit, set a price, list users, read network costs or make an `admin` key.
- Sending a form twice adds a credit once. A form from another website is refused.
- Every staff change is in the change log with that person's address.
- The gateway keeps serving while the portal or Resend is down.
- The tests use a real gateway with the fake backend, and send no email.

## Still open

- The public name of the customer site, and the sender's address. Both are settings, so building can start without them.
- Whether to add GitHub or Google sign-in later.
