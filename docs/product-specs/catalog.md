# The catalog file

One JSON file lists every model the gateway sells: the runner app that serves it, how to reach it, and its price.
Set `GATEWAY_CATALOG_FILE` to its path. The gateway reads it **once, at startup**, so a change needs a restart.

[catalog.example.json](../../deploy/livepeer/gateway/config/catalog/catalog.example.json) has a chat model and a
realtime model. Its prices are examples.

## A model

| Setting | Meaning |
| --- | --- |
| `name` | The model name clients send |
| `app` | The app its runners register under |
| `mode` | `native`, the default, [passes SDK messages through](native-inference.md). `validated` [translates](compatibility.md) for a runner that speaks only OpenAI chat. `realtime` holds [live sessions](realtime.md) |
| `realtime` | [How to reach](realtime.md#configure-a-realtime-model) a realtime model's runner |
| `price` | What customers pay, below |
| `display_name`, `description`, `release_date` | Shown in [model lists](models-and-responses.md#model-lists) |

A `validated` model also takes the [translation settings](extended-generation.md#livepeer-route-capabilities).

## A price

| Setting | Meaning |
| --- | --- |
| `version` | A name for this price, never used for another. Required |
| `currency` | Three letters; `usd` by default |
| `input_per_million`, `output_per_million` | For tokens. Both are required for any model that isn't realtime |
| `cached_input_per_million` | For cached input tokens; the input rate by default |
| `per_minute` | For a realtime model, instead of the token rates |
| `hold` | What each running request sets aside from a [prepaid balance](../design-docs/accounting.md#prepaid-balances); 0.05 by default. With 0, requests run while any balance is left. Not for a realtime model, which holds its next minute |

Write rates as strings, so that no digit is lost.

**To change a price**, change the rate, give it a new `version` and restart. The gateway keeps every version in the
accounting database, and a request keeps the price it started with. Using a version again with another rate stops
the gateway from starting. Going back to an earlier version with its own rate works.

## Rules

- With customer billing on (`GATEWAY_ACCOUNTING_DB`), every model needs a price, here or from `gateway prices set`.
  Without one the gateway doesn't start. With billing off, prices aren't used.
- The file replaces `GATEWAY_MODEL_ROUTES`: setting both is an error. `GATEWAY_MODEL_NAME` and `GATEWAY_CHAT_APP` are
  ignored.
- `gateway prices set` refuses a model that the file prices.
- Any mistake stops the gateway from starting. The message names the model and the setting, except for a repeated
  model and app pair or one model with two modes, which give a general configuration error.
- It holds no secrets, so it can be kept in version control. Keys and payment settings stay in the environment.

Without the file, `GATEWAY_MODEL_ROUTES` and `gateway prices set` work as before. For a realtime model's price, use
`gateway prices set --model NAME --version VERSION --per-minute RATE`.
