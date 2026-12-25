# The portal

Web pages for the people who run a gateway and for its customers. To run them with your gateway, follow
[the deployment guide](../deploy/livepeer/README.md#the-web-portals). **They haven't sent a real email yet:** every test uses a stand-in for Resend.

One program runs as either portal. The **staff** portal belongs on a private network. The **customer** portal is meant for the internet, behind
your HTTPS proxy.

| Folder | What is in it |
| --- | --- |
| `brand/` | The name, colours and logo. Relaywell is a made-up company: put in your own |
| `server/` | The portal server, in Python: sign-in, sessions, and the calls to the gateway |
| `web/` | The pages, in React and TypeScript: one site for staff and one for customers, from shared parts |

## Settings

Compose has its own names for a few of these, because one `.env` serves both portals: see the end of [`.env.example`](../deploy/livepeer/gateway/.env.example).

| Setting | What to give |
| --- | --- |
| `PORTAL_KIND` | `staff` or `customer` |
| `PORTAL_PUBLIC_URL` | The address people type, such as `https://portal.example.com`. Only this computer may use `http://` |
| `PORTAL_GATEWAY_URL` | The gateway's [private port](../docs/product-specs/admin-api.md), such as `http://gateway:8001` |
| `PORTAL_GATEWAY_KEY` | A gateway key: with the `admin` permission for staff, and `portal` for customers. Never the other way round |
| `PORTAL_GATEWAY_API_URL` | Customers only: the gateway's public port as the portal reaches it, such as `http://gateway:8000`. [The playground](#the-playground) sends requests there |
| `PORTAL_API_URL` | Customers only: where their programs reach the gateway, such as `https://api.example.com`. The home page shows it in ready-made code |
| `PORTAL_STAFF_EMAILS` | Staff only: who may sign in, with commas between the addresses |
| `PORTAL_CUSTOMER_URL` | Staff only: the address of the customer portal, for the link in invitations. Without it, none can be sent |
| `RESEND_API_KEY` | Your [Resend](https://resend.com) key |
| `RESEND_API_URL` | Your own base URL, if you don't use Resend's |
| `PORTAL_EMAIL_FROM` | A sender your Resend account may use, such as `Relaywell <codes@example.com>` |
| `PORTAL_DATABASE` | Where to keep codes and sessions. `/data/portal.db` unless set |
| `PORTAL_SITE_DIR` | The folder of built pages, with `staff` and `customer` in it. The image sets this |
| `PORTAL_BRAND_FILE` | Your `brand.json`. The name in it signs the emails. The image sets this too |
| `FORWARDED_ALLOW_IPS` | The address of your proxy, as the portal sees it |

**Set `FORWARDED_ALLOW_IPS` for the customer portal.** One network address can ask for 20 codes an hour. Without this setting every
customer seems to come from your proxy, and together they use up that limit. Compose sets it for a proxy on the same computer.

## Staff pages

| Page | What it does |
| --- | --- |
| Overview | Shows requests, sales, network cost and margin for today, 7 days or 31 days, by model, user or day |
| Users | Finds users by name, address or ID, or by a low balance. Adds one, with a first credit and an invitation if you like |
| One user | Shows the balance and credits; adds credit or takes it back; creates, replaces and revokes keys; changes, invites or disables the user |
| Requests | Lists requests, the newest first, by time, model, outcome or user |
| One request | Shows what was used, the charge and the network cost; corrects the charge; looks the cost up again |
| Prices | Shows what is for sale, sets a price, and takes a model off sale |
| Network | Shows what the gateway may still spend, and adds to it. Lists the runners found for each model |
| Change log | Shows who changed what, from these pages, the admin API and the `gateway` command |

- **Money, keys and prices ask first.** Each question shows what will change, such as the balance before and after. If an answer gets lost, trying again in the same dialog can't move
  the money twice.
- **The overview says what it leaves out.** A network cost that isn't known yet can't be added, so the page counts the requests that are missing. Days start at midnight where
  the reader is.
- **The overview warns when the allowance runs low**, or can't be read. Once it is spent, every customer's requests fail.
- **An invitation is an email with a link, and the link holds no secret.** Only someone who reads mail at that address can sign in. You can send it again; to withdraw
  it, disable the user. The change log shows that the user was added, but not that an email was sent; the portal's own log has that, with the user's ID.
- **A new user is added in steps:** the user, then the credit, then the invitation. If one fails, the page says so and does none of the later ones. Finish on the user's page.
- **A new key is shown once.** The page forgets it when the dialog closes.
- **Keys made here call models, or read their owner's usage.** To make one with the `admin` or `portal` permission, use
  [the `gateway` command](../docs/product-specs/admin-api.md).

## Customer pages

| Page | What it does |
| --- | --- |
| Home | Shows the balance, what running requests hold, and the credits. Gives code to copy for each SDK, with the right address and a model that works there now |
| Playground | Tries each endpoint with its own SDK, and shows the answer and what it cost |
| Keys | Creates, replaces and revokes the customer's own keys |
| Usage | Shows requests, charges and tokens for today, 7 days or 31 days, by model or day, and lists each request |
| Models | Lists what is for sale, and its price. Anyone can read it without signing in |

**Customers never see** network costs, margins, other customers, or the reasons that staff gave for a credit or a correction.

### The playground

A customer picks an endpoint and a model, fills in a form, and reads the answer as text or a table, looks at pictures, plays the sound, or talks with the model. No page shows JSON.

| SDK | Endpoints |
| --- | --- |
| OpenAI | Chat, Responses, Completions, Embeddings, Moderation, Decisions, Compaction, Token count, Models |
| OpenAI images | Image generation, Image edits, Image variations |
| OpenAI audio | Speech, Transcription, Translation, Realtime |
| Anthropic | Messages, Token count, Models |
| TypeSafe | System One, Models |

- **Each try is a real request**, paid from the customer's balance. Below the answer the page says how long it took, what it used and what it cost.
- **It runs the real JavaScript SDKs**, so what works here works in a program. The same request is there to copy in Python and JavaScript.
- **It offers only models that serve the endpoint now** and have a price. An endpoint without one says "no model yet".
- **Stop ends an answer**, and so does leaving the page. What was made until then is charged.
- **An answer can't load anything.** Markdown is shown, but not its pictures or HTML, because a picture's address could send the conversation to somebody else.
- **Nothing is kept.** A conversation is gone when the page is left.
- **Files go straight to the model.** They may be 8 MB together, which is the gateway's own limit. The page checks that before it sends them. What a model makes can be downloaded.
- **A sound is played once all of it has arrived.** A program can play it sooner. Raw samples, `pcm`, aren't offered, because browsers can't play them.
- **The forms have the common settings.** Tools, structured answers and pictures in a message still need a program.

**Realtime is a phone call with a model.** It is paid by the minute while it is open, also while nobody speaks, and the page shows the time and the cost so far.

- A person talks, types, or does both, and can interrupt an answer. The browser asks for the microphone before the call starts.
- If the model fails, the page says so in plain words, and the call goes on. What the model's program reported isn't shown.
- Hanging up ends the call, and so does leaving the page. So do two minutes in which nobody says anything.
- **Let your proxy pass WebSockets** to the customer portal, and leave them open as long as [the longest session](../docs/product-specs/realtime.md#configure-a-realtime-model).
- A microphone needs an `https://` address, or `localhost`. Firefox also needs something to play sound with. Without it, the page says so before the call starts.

**Search engines may index one page, `/models`.** The server writes today's prices into it, so it needs no script. Every other page, and the whole
staff portal, says `noindex`. To keep `/models` out as well, have your proxy add the header `X-Robots-Tag: noindex`.

## What it does

- **Signing in.** A person gets a six-digit code by email. It works once, for 10 minutes, for 5 tries, and only in the browser that asked.
  An address can get 5 codes an hour. The answer is the same, and as fast, for an address that nobody has.
- **Staying signed in.** Staff for 12 hours, customers for 7 days. Every call checks again, so disabling a user, changing their address or
  taking a staff address off the list ends their access at once.
- **Calls.** A browser can make only the calls listed in [`calls.py`](server/src/inference_portal/calls.py). A customer's calls don't
  name a customer: the portal adds the one who is signed in. For staff, it adds their address, which the gateway's
  [change log](../docs/product-specs/admin-api.md) keeps.
- **Models.** Under `/api/playground/v1`, a signed-in customer's browser can call the models with an SDK. The portal swaps the key for its own and
  [names the customer](../docs/product-specs/admin-api.md#call-a-model-for-a-customer), who pays. It passes on only the calls listed in [`playground.py`](server/src/inference_portal/playground.py),
  and live calls through [`voice.py`](server/src/inference_portal/voice.py).
- **Other websites** can't send a form to it or start a call: a change must come from the portal's own pages.

The database holds hashes, so a copy of it signs nobody in. Nothing in the logs names a person: `email_failed` means that Resend refused an
email, and `gateway_unreachable` that the gateway didn't answer or refused the portal's key.

## Working on it

You need Python 3.12 with uv, Node 26 and pnpm 12. You don't need a Resend account.

| Command | What it does |
| --- | --- |
| `make run-portal` | Runs a gateway with [mock models](../live-runner/mock/README.md) and both portals on your computer, for free. Each email's code is printed instead of being sent |
| `make check-portal` | Lint, types and tests of the server and the pages. Both fail below 95% coverage |
| `docker build --tag inference-portal:local portal` | Builds the image. `python3 scripts/smoke-portal-image.py` then starts it as each portal |
| `make check-portal-journeys` | Walks through the pages in Chrome, Firefox and Safari's engine, in both themes, with accessibility checks |

Both use ports 18102 to 18105. To run a second copy, set `LOCAL_PORT` to another first port.

The browsers come from `pnpm exec playwright install --with-deps` in `web/`. If your computer can't run Safari's engine, add
`--project=chromium --project=firefox` to `pnpm journeys`; CI runs all three. On a computer without a sound device, Firefox needs a
virtual one for the spoken call, such as `pulseaudio --start`.

### How the pages are arranged

| File | Job |
| --- | --- |
| `*.view.tsx` | Markup from props. Lint refuses one that loads data, or that imports the client, the queries or a model |
| `*Page.tsx` | Calls the hooks, and shows loading, a problem or the view |
| `*.queries.ts` | What to load or change, and what to refresh afterwards |
| `*.model.ts` | Plain functions that change data into what a view shows |
| `src/api/request.ts` | The only call to the network, apart from the socket that the SDK opens for a live call |
| `src/api/sdks.ts` | The three SDKs, which the playground loads when they are first used |

The client in `src/api/generated` is made by `pnpm generate` from the files in `web/api`. After changing the gateway's private API or
[`calls.py`](server/src/inference_portal/calls.py), run `uv run python scripts/describe.py` in `server/`. CI fails if you forget.

**Your own brand:** change `brand/brand.json`, the two logos, one for each theme, and `icon.png`, which search engines show. Then build again.
