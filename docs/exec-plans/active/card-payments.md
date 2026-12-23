# Release C: customers top up by card

Status: proposed on 23 December 2026. Nothing is built. The [questions](#questions-for-the-owner) need the owner's answers first.
It follows the [public and admin APIs plan](public-and-admin-apis.md#release-c-card-payments), and corrects one point in it.

Customers [prepay](../../design-docs/accounting.md#prepaid-balances), but only an administrator can add to a balance. This plan lets a customer
pay by card, and lets them manage their own keys.

## Recommendation

Use Stripe Checkout, where the customer types their card on Stripe's own page. Card details never reach this project. The pages and
the payment code belong to the customer side of the [portal](admin-ui.md), so the gateway holds no payment secrets and its public port serves only SDKs.

```text
1. customer ──> portal: "add $20"
2. portal ────> Stripe: create a Checkout Session for that user and amount
3. customer ──> Stripe's page: pays
4. Stripe ────> portal: a signed webhook, "this session was paid"
5. portal ────> gateway: POST /admin/users/{id}/credits, operation_id = the session's ID
```

## Rules for the money

- **Only the webhook adds credit**, never the page a customer returns to. They may close the browser first, as
  [Stripe warns](https://docs.stripe.com/checkout/fulfillment).
- **The operation ID is the Checkout Session's ID, not the event's.** The earlier plan said the event's. Stripe
  [may report one payment in two events](https://docs.stripe.com/webhooks), and each has its own ID, so that rule could have added the money twice.
- **Credit only a session whose status is `paid`.** Bank transfers finish the form days before the money arrives. The first release takes only cards.
- **The user and amount come from the session**, which the portal made and Stripe signed. They never come from the browser.
- **If the gateway is down, the webhook answers with an error**, and Stripe sends it again. A daily check compares Stripe's paid sessions with the gateway's
  credits, and reports any difference.
- **A refund or a lost dispute is a negative credit**, with Stripe's refund or dispute ID as the operation ID. A balance may go
  below zero, and then the customer's requests stop.
- **Limits:** a smallest and largest top-up, and a daily limit for a new customer, because stolen cards are often tried on prepaid services.

## Customer pages

| Page | What it shows |
| --- | --- |
| Balance | What is available and what running requests hold; "add credit"; earlier top-ups with Stripe's receipts |
| Keys | Create, rotate or revoke their own keys |
| Usage | Their requests and charges, by day and model |
| Models | What is for sale, and its price |

## What the gateway must add first

| Gap today | Change |
| --- | --- |
| Only an `admin` key can add credit. If a public server's key were stolen, the thief could change every price and user | A narrower permission, `customers`: create users; read balances and usage; add credit; manage keys that have only customer permissions. No prices, corrections or reports on margin |
| That key could still add any amount of credit | A daily limit on the credit it may add, set by the operator |
| A user has only a name | An `external_id`, unique, which links the user to their sign-in account |

The portal needs a small database of its own, for sign-in accounts and Stripe customer IDs. Balances stay in the gateway.

## Work

1. Add the three gateway changes, with tests.
2. Build the customer sign-in, and the balance, keys and usage pages.
3. Add Checkout, the webhook, refunds and disputes, in Stripe's test mode.
4. Add the daily check and the limits.
5. Try it with one real card and a refund, then open it to customers.

The first two steps are useful without Stripe. The [admin pages](admin-ui.md) should come first, because staff need them to help a customer whose payment went wrong.

## Acceptance

- Paying once adds the money once, even when each webhook arrives twice, in any order, or while the gateway is down.
- A webhook with a wrong signature, an unpaid session and a cancelled session add nothing.
- A refund takes back its amount once.
- One customer can't see or change another's balance, keys or usage.
- The portal's gateway key can't set a price, read margins, create an `admin` key or go over its daily limit.
- The totals in Stripe and in the gateway agree after a day of test payments.

## Questions for the owner

| Question | Recommendation |
| --- | --- |
| 1. Is Stripe the provider, and which company's account receives the money? | Stripe; the owner must open or name the account |
| 2. Who may sign up: anyone, or people you invite? | Invited people first, which also limits stolen cards |
| 3. Which amounts? | $10, $25, $50 and $100; at most $100 a day for a new customer |
| 4. Can a customer get unused credit back, and does credit expire? | Refund on request, by staff; no expiry. Have the terms checked by a lawyer |
| 5. Who handles sales tax? | Ask an accountant before launch; Stripe can calculate it |
| 6. Automatic top-ups when a balance runs low? | Later. They need a saved card and clear consent |
| 7. Give new customers free credit? | Not at first; it attracts fake accounts |
