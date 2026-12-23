# Embeddings, decisions, moderation and more

These endpoints work as in OpenAI's and Anthropic's APIs. The request and the answer pass unchanged, except as noted here.

**No runner on the network declares them yet.** They have been tested only on
[mock runners](../../live-runner/mock/README.md).

| Endpoint | SDK call | The customer pays for |
| --- | --- | --- |
| `POST /v1/embeddings` | `embeddings.create` | The tokens of the input |
| `POST /v1/decisions` | `decisions.create` | Tokens in and out |
| `POST /v1/moderations` | `moderations.create` | The characters of the text |
| `POST /v1/completions` | `completions.create`, the older text API | Tokens in and out |
| `POST /v1/responses/compact` | `responses.compact` | Tokens in and out |
| `POST /v1/responses/input_tokens` | `responses.input_tokens.count` | Nothing |
| `POST /v1/messages/count_tokens` | `messages.count_tokens`, in Anthropic's SDK | Nothing |

The runner reports the tokens. For moderation it reports nothing, so the gateway counts the characters itself. An answer without
its token usage, or without any results, fails with a 502 and isn't charged.

**Counting is free to the customer, but not to you:** the runner is paid for the request. The customer still needs a balance that covers the
model's [`hold`](catalog.md#a-price).

## What is refused

These get an HTTP 400 before anything is paid:

- **`stream: true`**, except for completions.
- **A decision with a link to an image.** Send the image itself, as a data URL. A runner that follows links could be made to read
  its own files or network. TypeSafe's [System One](system-one.md) has the same rule.
- **An image to moderate**, because the price is for text. Empty text is refused too.
- **`previous_response_id` or `conversation`** when compacting or counting, because the gateway [stores no responses](sdk-alterations.md#what-is-refused).
- **A request that names no model.** OpenAI has a default for moderation, and this gateway has none.
- **A model with no price in the right unit**, or whose runners don't serve the endpoint.

## Limits and streams

- An answer may be 8 MiB, and embeddings 32 MiB. A client that asks for many long vectors should use base64, as OpenAI's SDK does.
- A streamed completion is treated [like a streamed chat](sdk-alterations.md#token-usage-on-streamed-chat-completions): the gateway asks the
  runner for token usage and hides it from a client that didn't ask. A client that leaves early pays for the words so far.

## Model lists

Models for embeddings, decisions and moderation are in OpenAI's [model list](models-and-responses.md#model-lists) when they have a price and a free
runner. The other endpoints belong to models that chat, and don't list a model by themselves.

## Configure a model

Give it a runner app and a price in the [catalog file](catalog.md). Moderation is priced by the character, and the rest by tokens:

```json
[
  {
    "name": "qwen3-embedding",
    "app": "your-team/embedding/qwen3",
    "price": {"version": "embedding-1", "input_per_million": "0.01", "output_per_million": "0"}
  },
  {
    "name": "guard",
    "app": "your-team/moderation/guard",
    "price": {"version": "guard-1", "per_million_characters": "0"}
  }
]
```

The runner's metadata must declare each endpoint, as in the [published profiles](../../live-runner/contract/profiles.json). It has room for about four
endpoints ([known limit](../exec-plans/tech-debt-tracker.md)). The fake backend and `validated` routes serve none of these.
