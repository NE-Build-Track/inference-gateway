# The portal: web pages for staff and customers

Status: in progress. The gateway changes are built and in review. The owner agreed to the main choices on 23 December 2026, listed [below](#agreed-with-the-owner), and to start that day.
People can sign in to both sites. All pages, invitations and the Compose services are built. The trial with a real Resend key is still to come.

Staff manage users, keys, balances and prices with `curl` or the `gateway` command, and customers can see nothing for themselves. The portal
gives both of them web pages. Paying by card comes later, in [its own plan](card-payments.md).

## Agreed with the owner

- One portal, run as two containers from one image: a private one for staff and a public one for customers.
- People sign in with a code sent to their email through [Resend](https://resend.com). GitHub and Google sign-in are optional, and come later.
- Only people on a list may sign in as staff.
- Customers join by invitation only.
- Customer pages don't wait for card payments. Until those exist, staff add credit.
- The web apps use React, TypeScript and pnpm. Views hold no data loading or transformation. Tests cover at least 95%.
- Anyone can see one page without signing in: the models and their prices. Search engines can index it, so it is made into plain HTML.
- English only, with dates and money formatted for the reader. The last two versions of Chrome, Edge, Firefox and Safari.
- Dependencies start current and stay current. Three of the owner's web skills guide the work.

## Where it runs

```text
INTERNET
  customers' SDKs ──https──> your proxy ──> gateway :8000          public API, unchanged
  customers' browsers ─────> your proxy ──> portal-customer :8003 ──> gateway :8001, and :8000 for the playground

PRIVATE (VPN or SSH tunnel)
  staff browser ───────────> portal-staff :8002 ──> gateway :8001  admin API and /builder

Both portals ──https──> Resend, or the address in RESEND_API_URL
```

- Both containers join the gateway's Compose network, behind a profile that is off by default. The gateway's admin port stays private.
- `portal-staff` listens on the host's loopback address. `portal-customer` does too, and your proxy gives it HTTPS and a public name.
- If the portal or Resend stops, customers' API requests keep working, and the `gateway` command still does everything.
- The code lives in this repository, with its own packages and image.

| | `portal-staff` | `portal-customer` |
| --- | --- | --- |
| Gateway key | `admin` | A new, limited permission |
| Builder Core key | Yes, from release 2 | No |
| Who may sign in | Addresses in `PORTAL_STAFF_EMAILS` | Users with that email in the gateway |
| Its own data | Sessions and codes | Sessions and codes |

The two share nothing but the image. Users and balances stay in the gateway, so the pages can't disagree with it.

## Technology

| Part | Choice |
| --- | --- |
| Browser app | **React** 19 and **TypeScript** 7 in strict mode, built with Vite 8 |
| Packages | **pnpm** 12 only, on Node 26, the current LTS. Node is used to build and test, and isn't in the running image |
| Pages and links | React Router |
| Loading and changing data | TanStack Query, over a client that Orval generates from the API's own description |
| Styling | Plain modern CSS: cascade layers, design tokens, light and dark themes. No Tailwind and no component library |
| Dialogs, menus, tooltips | The browser's own `<dialog>` and `popover` |
| Checks | Biome for lint and format, `tsc` for types |
| Tests | Vitest, in a real browser; Playwright with axe for whole journeys |
| Portal server | FastAPI, as the gateway uses. It serves the built app, signs people in, and calls the gateway |

The staff app and the customer app are two builds that share components. Each container serves only its own, so the public one has no staff code.

**These were tried together** on 23 December 2026 in a throwaway app: generated client, types, build, lint, browser tests and audit all passed. The trial changed three choices:

- **ESLint is out.** Its TypeScript plugin doesn't accept TypeScript 7 yet, and Biome covers what we need.
- **`@hey-api/openapi-ts` is out.** It crashes on TypeScript 7, and brought in seven known vulnerabilities. Orval works and brings none.
- **React's types don't know `commandfor` yet**, the HTML attribute that opens a dialog. A few lines in the project add it.

Browser code never gets the gateway's keys. The portal server adds them:

- **Staff:** it passes a fixed list of calls to the admin API, and adds the staff member's address.
- **Customers:** it has its own small API, such as "my balance". The customer comes from the session, never from the request.

## Brand

The portal belongs to **Relaywell, a made-up company**. The name, logo and colours sit in one place, so that an operator can put in their own.

| Part | Choice |
| --- | --- |
| Logo | One line that branches into three: one key, many models |
| Main colour | Blue `#1b3be0`, with white text on it |
| Accent | Yellow `#ffcf33`, used sparingly and never for text |
| Text | `#10131f` on white. The dark theme uses `#0d1024`, with the logo in `#8fa2ff` |
| Type | Archivo, slightly wide, served from our own site |

Pages, emails and search results must not suggest that Relaywell is a real business: no invented customers, reviews, addresses or legal claims.

## How the React code is arranged

Each feature has the same files, and each file has one job:

| File | Job | May not |
| --- | --- | --- |
| `UserTable.view.tsx` | **View.** Takes props, returns markup | Fetch, transform, or import the client, the queries or the model |
| `UsersPage.tsx` | **Container.** Calls hooks; shows loading, error or the view | Contain layout, or change data into another shape |
| `users.queries.ts` | **Data.** What to load or change, how it is cached, and what to refresh after a change | Return markup |
| `users.model.ts` | **Transformations.** Plain functions from API data to what a view shows | Use React or the network |
| `users.types.ts` | The types a view's props use | Contain logic |
| `src/api/` | The generated client, and the only call to `fetch` | Be edited by hand, except for that call |

- **Lint enforces the view rule.** In the trial, a view that imported a query, imported the client or called `fetch` failed the check.
- Views keep only the state of the screen itself, such as which tab is open. No component loads data in `useEffect`.
- **Money stays a string from the ledger to the screen.** JavaScript numbers would lose digits.

## Tests

- **At least 95% of lines, branches, functions and statements**, or the build fails. It covers the React code and the portal server, each on its own. Only generated
  code and the one-line starting files are left out.
- Component tests run in a real browser, because the simulated ones don't fully support dialogs and popovers.
- Coverage shows which code ran, not that it is right. So the sign-in, money and "one customer can't see another" rules in
  [Acceptance](#acceptance) each get their own test.
- Every page is checked with axe for accessibility, in both themes.

## Dependencies

- **Start on the newest stable version of everything**, with exact versions in the lockfile. CI refuses an install that differs from it.
- **New releases wait.** pnpm skips versions less than a day old by default, because a hijacked release is usually found quickly. We set three days.
  Security fixes may skip the wait.
- **Install scripts are blocked** unless we approve the package.
- **Dependabot** opens grouped updates each week, and security fixes at once, for the web packages, the gateway's Python packages, the Docker base images and the
  CI actions. Each SDK gets its own pull request.
- CI fails on a known vulnerability of high or critical severity in the web packages. Dependabot reports those in the Python packages.
- Before adding a package: does the browser already do it, is it maintained, and does it accept our versions?


## The owner's web skills

Three skills guide the web work. They are copied into `.claude/skills/`, with their source commit and CC BY 4.0 licence noted, so that every contributor gets the same
version. `AGENTS.md` will say when to use each.

| Skill | Where it applies |
| --- | --- |
| [modern-css](https://github.com/mikezupper/modern-css-skill) | All styling. It is why there is no Tailwind or component library |
| [semantic-html](https://github.com/mikezupper/semantic-html-skill) | Which elements views use, forms, tables, landmarks and accessibility. Its ban on CSS, classes and scripts is for static pages, so it doesn't apply |
| [google-seo](https://github.com/mikezupper/google-seo-skill) | Only pages that anyone can open. Everything behind sign-in is marked `noindex` |

## Signing in by email

1. A person types their email address. The page always says "if this address has an account, we sent a code".
2. For a known address, the portal sends a six-digit code through Resend.
3. The person types the code in the same browser, and is signed in: staff for 12 hours, customers for 7 days.

| Rule | Why |
| --- | --- |
| A code works once, for 10 minutes, for 5 tries, and only in the browser that asked. A new code ends the old one | Guessing or stealing one is hard |
| At most 5 codes an hour for one address, and 20 for each IP address | Nobody can flood a person's inbox or your Resend account |
| Codes and session tokens are stored as hashes, and never logged | A copied database signs nobody in |
| Emails go only to addresses that are already known | The form can't be used to send mail to strangers |
| Disabling a user, or removing a staff address, ends their sessions at the next page | Access stops at once |

Whoever can read a person's email can sign in as them. That is normal for this method, but it makes staff mailboxes important: they should have two-step sign-in.

**Settings:** `RESEND_API_KEY`, `RESEND_API_URL` for your own base URL, and `PORTAL_EMAIL_FROM`, a sender that your Resend account may use. The
SDK's address can be changed; this is tested with its version 2.60.0. The key is a secret and stays in `.env`.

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
| Network | See the runners found; see and add to what the gateway may spend, with a warning before it runs out | 2 (built) |

Anything that moves money or stops service shows what will change and asks for confirmation.

## Customer pages

| Page | What it shows |
| --- | --- |
| Home | The balance, what running requests hold, and how to connect an SDK |
| Keys | Create, rotate or revoke their own keys |
| Usage | Their requests and charges, by day and model |
| Models | What is for sale, and its price. Anyone can see it without signing in |

Customers never see network costs, margins or other customers. To add credit they contact you, until card payments exist.

## What the gateway must add first

| Gap today | Change |
| --- | --- |
| A user has only a name | An optional `email`, unique, which the change log leaves out |
| The public container would need an `admin` key | A `portal` permission: look up one user by exact email; read that user's balance, credits and usage; manage keys that can't be `admin`; read the prices for sale. No list of users, adding credit, setting prices, corrections or network costs. [Its endpoints](../../product-specs/admin-api.md#for-the-customer-portal) are its own |
| The change log names the key, and staff would share one | A header with the staff member's address, saved with each change |
| `/admin/users` returns everyone, without balances | Search, pages and balances |
| The API describes what it accepts, but not one of its 25 answers | Describe them all, so that the browser client and its types can be generated |

A stolen `portal` key could still read or replace the keys of a customer whose email or user ID the thief knows. So the gateway's
admin port stays private, and only `portal-customer` holds that key.

## Work, as stacked PRs

1. Dependabot, and the gateway's Python packages brought up to date (#68 and #69).
2. The gateway changes above, with a database migration: first the addresses, permission, staff names and search, then the described answers.
3. [The portal server](../../../portal/README.md): email sign-in with a fake Resend, the calls to the gateway, and its coverage gate in CI.
4. Both React apps with their sign-in page, the skills, and their coverage gate.
5. Staff pages: first users, credit and keys, then requests, prices, the change log and the overview.
6. Customer pages and invitations.
7. Compose services, documentation, and a trial with your Resend key.

## Acceptance

- Nobody sees a page without signing in, and an unknown address gets the same answer as a known one.
- A used, old, replaced or wrongly guessed code fails, and so does a code from another browser.
- One customer can't reach another's balance, usage or keys, even by changing an address in the browser.
- No page, email or log holds the gateway's, Builder Core's or Resend's key. A customer's new API key shows once, and is never emailed.
- The `portal` permission calls a model only for a customer it names, who pays. It can't add credit, set a price, list users, read network costs or make an `admin` key.
- Sending a form twice adds a credit once. A form from another website is refused.
- Every staff change is in the change log with that person's address.
- The gateway keeps serving while the portal or Resend is down.
- The tests use a real gateway with the fake backend, and send no email.
- Lint fails on a view that loads or transforms data, and the build fails below 95% coverage.
- Every page works with the keyboard alone, in both themes, and on a phone.

## Still open

| Question | Where it stands |
| --- | --- |
| The customer site's address, and the email sender | Needed for the last step only |
| GitHub or Google sign-in | Later |
