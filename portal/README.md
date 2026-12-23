# The portal

Web pages for the people who run a gateway and for its customers. **It isn't finished:** the server signs people in and passes their calls
to the gateway, but there are no pages yet. [The plan](../docs/exec-plans/active/portal.md) says what comes next.

One program runs as either portal. The **staff** portal belongs on a private network. The **customer** portal is meant for the internet, behind
your HTTPS proxy.

| Folder | What is in it |
| --- | --- |
| `brand/` | The name, colours and logo. Relaywell is a made-up company: put in your own |
| `server/` | The portal server, in Python: sign-in, sessions, and the calls to the gateway |

## Settings

| Setting | What to give |
| --- | --- |
| `PORTAL_KIND` | `staff` or `customer` |
| `PORTAL_PUBLIC_URL` | The address people type, such as `https://portal.example.com`. Only this computer may use `http://` |
| `PORTAL_GATEWAY_URL` | The gateway's [private port](../docs/product-specs/admin-api.md), such as `http://gateway:8001` |
| `PORTAL_GATEWAY_KEY` | A gateway key: with the `admin` permission for staff, and `portal` for customers. Never the other way round |
| `PORTAL_STAFF_EMAILS` | Staff only: who may sign in, with commas between the addresses |
| `RESEND_API_KEY` | Your [Resend](https://resend.com) key |
| `RESEND_API_URL` | Your own base URL, if you don't use Resend's |
| `PORTAL_EMAIL_FROM` | A sender your Resend account may use, such as `Relaywell <codes@example.com>` |
| `PORTAL_DATABASE` | Where to keep codes and sessions. `/data/portal.db` unless set |
| `PORTAL_SITE_DIR` | The folder of built pages |
| `PORTAL_BRAND_FILE` | Your `brand.json`. The name in it signs the emails |
| `FORWARDED_ALLOW_IPS` | The address of your proxy, as the portal sees it |

**Set `FORWARDED_ALLOW_IPS` for the customer portal.** One network address can ask for 20 codes an hour. Without this setting every
customer seems to come from your proxy, and together they use up that limit.

## What it does

- **Signing in.** A person gets a six-digit code by email. It works once, for 10 minutes, for 5 tries, and only in the browser that asked.
  An address can get 5 codes an hour. The answer is the same, and as fast, for an address that nobody has.
- **Staying signed in.** Staff for 12 hours, customers for 7 days. Every call checks again, so disabling a user, changing their address or
  taking a staff address off the list ends their access at once.
- **Calls.** A browser can make only the calls listed in [`calls.py`](server/src/inference_portal/calls.py). A customer's calls don't
  name a customer: the portal adds the one who is signed in. For staff, it adds their address, which the gateway's
  [change log](../docs/product-specs/admin-api.md) keeps.
- **Other websites** can't send a form to it: a change must come from the portal's own pages.

The database holds hashes, so a copy of it signs nobody in. Nothing in the logs names a person: `email_failed` means that Resend refused an
email, and `gateway_unreachable` that the gateway didn't answer or refused the portal's key.

## Working on it

```sh
make check-portal
```

It needs no Resend account. The tests run a real gateway with its fake backend, and a stand-in for Resend on your own computer. They fail
below 95% coverage.
