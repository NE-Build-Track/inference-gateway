# The playground: try every endpoint from the customer site

Status: accepted by the owner on 24 December 2026, and built the same day.

A customer who has just been invited must create a key and write a program before they can see one answer. The playground lets them try each
endpoint from a page, with the SDK they plan to use.

## Agreed with the owner

- It is a page for customers, and it can try every endpoint of each SDK.
- **It shows no raw JSON.** A person fills in a form, and reads text, pictures, players and tables.
- Each try is a normal request, paid from the customer's balance.
- Limits per customer, monitoring, card payments, GitHub and Google sign-in, video, files and batches all wait.

## How it works

```text
The page, with the real JavaScript SDK ──> portal-customer ──> gateway :8000  the model's answer
                                                          └──> gateway :8001  who is signed in, and what each model serves
```

| Decision | Why |
| --- | --- |
| The page runs OpenAI's, Anthropic's and TypeSafe's own JavaScript SDKs | What works here works in a customer's program. The page also shows the same call as code |
| Requests go through the portal, at `/api/playground/v1/...` | The browser holds no key, and the public API needn't take calls from other websites |
| The portal uses its own key, and names the customer in a header | A key made for each visit would fill the customer's list of keys, and would have to be kept somewhere |
| Only the `portal` permission may name a customer. An `admin` key can't | Each permission does one job. The portal's key could already make itself a key of the customer's |
| Answers are shown with `react-markdown`, without HTML or pictures | A model's words must not run a script, or load an address that holds the conversation |
| An SDK is loaded when it is first used | They are large, and most pages need none |
| Pictures are asked for as data, and never as links | A link would lead away from the portal, and the page's policy blocks pictures from elsewhere |
| The page asks the gateway what each model serves | It offers only what can work now, and says which endpoints have no model |
| A call goes through the portal's own socket, which checks which website opened it | A browser sends its cookies with a socket that any website opens |
| The portal takes a call before the gateway does, and sends a refusal as an `error` event | A browser can't read why a socket was refused |
| A call ends after two minutes in which nobody speaks | It is paid by the minute, and a forgotten tab would use up the balance |

## Acceptance

- A try is charged to the person who is signed in. Nothing in a request from the browser can change who pays.
- A key without the `portal` permission is refused when it names a customer, even its own owner.
- The portal passes on only the listed calls, and refuses one from another website.
- Words appear as the model makes them. Stopping an answer, or leaving the page, stops it at the gateway too.
- Every endpoint in the [compatibility contract](../../product-specs/compatibility.md) has a form, and an answer that a person can read. No page shows JSON.
- Without a runner, an endpoint says that no model serves it.
- Every endpoint can be tried on a developer's computer, for free, on [mock models](../../../live-runner/mock/README.md).
- It meets [the portal's own rules](../active/portal.md): lean views, 95% coverage, the keyboard, both themes and a phone.

## Steps

1. **Done.** The gateway takes the portal's key for a named customer, and lists what each model serves. The portal passes the calls on.
2. **Done.** Mock models for the text endpoints and System One in `make run-portal`, and the page with them.
3. **Done.** Images, speech, transcription and translation, with their mock models.
4. **Done.** Live voice, with a mock model that holds a session on a real node.
