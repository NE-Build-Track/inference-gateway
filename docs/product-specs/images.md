# Images

`POST /v1/images/generations` makes images from text, `/v1/images/edits` changes images you send, and
`/v1/images/variations` makes others like one. All three work as in OpenAI's API.

**No runner on the network can be sold yet.** On 23 December 2026 the network listed one FLUX.2 klein runner, whose metadata
is in a format the gateway [doesn't read](../design-docs/decisions.md#the-live-runner-standard-removed). These endpoints have been tested
only on [mock runners](../../live-runner/mock/README.md).

```python
from openai import OpenAI

client = OpenAI(base_url="https://your-gateway/v1", api_key=gateway_key, max_retries=0)
made = client.images.generate(model="flux", prompt="A quay at dawn", size="1024x1024")
```

The request and the answer pass unchanged. The runner decides which sizes, formats and other settings work, and its errors
reach the client as sent. With `response_format: "url"`, the link is the runner's own: the gateway stores no images.

## What is refused

These get an error before anything is paid:

- **`n` below 1 or above 10**, OpenAI's own limit.
- **`stream: true`**. Images arrive together, when all are finished.
- **An upload over 8 MiB**, with HTTP 413. That is [Builder Core's limit](https://github.com/NE-Build-Track/livepeer-builder-core/issues/371), for all the files of a request together.
- **An edit or variation that isn't a form with an image and one model.** OpenAI's API lets a client leave out the model; here it can't.
- **A model with no price by the image**, or whose runners don't serve the endpoint.

An answer over 32 MiB fails with a 502 and isn't charged. A detailed 1024-pixel PNG is about 4 MB as text, so ask for fewer
at a time if they are larger.

## What it costs

A customer pays `per_image` for each image that arrives, and never for more than `n`. Size and quality don't change the price: to charge
more for large images, sell them as another model, from a runner that makes them.

The most a request can cost is known before it starts, so a [prepaid balance](../design-docs/accounting.md#prepaid-balances) must
cover `n` images, and that is what is held.

| What happens | The customer pays |
| --- | --- |
| The images arrive | Each image |
| Fewer arrive than were asked for | Those that arrive |
| The client leaves before they arrive | Nothing |
| The runner returns an error, or no images | Nothing |

The network may still charge the operator when the customer pays nothing. A client that keeps leaving early costs you money.

`GET /admin/usage`, on the [private port](admin-api.md), reports `images`.

## Configure a model

Give the model its runner app and a price, in the [catalog file](catalog.md):

```json
{
  "name": "flux",
  "app": "your-team/image/flux",
  "price": {"version": "flux-1", "per_image": "0.014"}
}
```

Its runner's metadata must declare `image_generations`, `image_edits`, `image_variations` or several of them, as in the
[published profiles](../../live-runner/contract/profiles.json). A model with a free runner is in the OpenAI model list, and in no
other. The fake backend makes no images here.
