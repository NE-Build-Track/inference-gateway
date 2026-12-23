# The catalog file

One JSON file lists every model the gateway sells: the runner app that serves it, how to reach it, and its price.
Set `GATEWAY_CATALOG_FILE` to its path. The gateway reads it **once, at startup**, so a change needs a restart.

[catalog.example.json](../../deploy/livepeer/gateway/config/catalog/catalog.example.json) has a chat model, a
speech model, a transcription model and a realtime model, at the [example prices](#example-prices) below.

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
| `input_per_million`, `output_per_million` | For tokens. Both are required, unless one of the rates below replaces them |
| `cached_input_per_million` | For cached input tokens; the input rate by default |
| `per_minute` | For a realtime or [transcription](transcription.md) model, instead of the token rates |
| `per_million_characters` | For a [speech](speech.md) or [moderation](text-endpoints.md) model, instead of the token rates |
| `per_image` | For an [image model](images.md), instead of the token rates |
| `hold` | What each running request sets aside from a [prepaid balance](../design-docs/accounting.md#prepaid-balances); 0.05 by default. With 0, requests run while any balance is left. Not for a realtime model, which holds its next minute, or a speech or image model, which holds its whole charge |

Write rates as strings, so that no digit is lost.

**The file sets only a model's first price.** After that the accounting database decides, so change a price with
`gateway prices set` and a new `version`. A restart keeps the database's price. If the file says something else, the
log line `catalog_price_ignored` names the model. The database keeps every version, and a request keeps the price it
started with.

To stop selling a model, use `gateway prices retire VERSION`. A restart doesn't bring its price back.

## Example prices

Close to what other providers charged on 22 December 2026, in US dollars. Check them again before you sell.

| Model | Input | Cached input | Output | Market |
| --- | --- | --- | --- | --- |
| Qwen3.8 27B | 0.20 | 0.05 | 1.90 | [24 offers](https://openrouter.ai/qwen/qwen3.8-27b): 0.035 to 0.99 in, 1.05 to 3.20 out |
| Gemma 4 26B | 0.10 | 0.05 | 0.30 | [18 offers](https://openrouter.ai/google/gemma-4-26b-a4b-it/pricing): 0.03 to 0.15 in, 0.12 to 0.60 out |
| Clef-flash | 0.038 | | 0 | [Cloudflare's own rate](https://developers.cloudflare.com/workers-ai/models/clef-flash/) |

The rates are for a million tokens. A voice agent is $0.06 a minute, when [Deepgram](https://deepgram.com/pricing) asks
$0.075 with the model included, and [OpenAI's GPT-Live](https://developers.openai.com/api/docs/pricing) $0.05 without it.

Speech is $0.80 for a million characters. Others ask [$0.62](https://openrouter.ai/hexgrad/kokoro-82m) and
[$0.80](https://deepinfra.com/hexgrad/Kokoro-82M/api) for Kokoro, and OpenAI [$15](https://developers.openai.com/api/docs/models/tts-1)
for its own `tts-1`.

Transcription is $0.0018 a minute. Hosted Whisper large v3 [costs $0.0004 to $0.0018](https://openrouter.ai/openai/whisper-large-v3/providers),
and OpenAI asks about $0.006 for its own `whisper-1`.

An image is $0.014. For one megapixel from FLUX.2 klein, others ask [$0.005](https://fal.ai/models/fal-ai/flux-2/klein/4b/llms.txt) to
[$0.014](https://openrouter.ai/black-forest-labs/flux.2-klein-4b/api). On 23 December the one image runner on the network asked $0.02 for each
job, so this price would lose money there.

Embeddings are $0.01 for a million tokens, as [others ask](https://openrouter.ai/qwen/qwen3-embedding-8b/providers) for Qwen3 Embedding 8B; OpenAI
asks [$0.02](https://developers.openai.com/api/docs/models/text-embedding-3-small) for its small model. Moderation is
[free at OpenAI](https://developers.openai.com/api/docs/guides/moderation), so set its price to 0 or cover your cost.

**Compare them with what your runners charge you.** A runner may ask a flat price for each request, and the gateway has
no minimum charge, so short requests can lose money at these rates. At $0.00012 a request, Gemma breaks even at about
600 tokens in and 200 out. The [admin API's reports](admin-api.md) show the margin.

## Rules

- With customer billing on (`GATEWAY_ACCOUNTING_DB`), a model without a price isn't for sale: it isn't listed, requests
  for it get a 400, and `model_not_for_sale` in the log names it at startup. With billing off, prices aren't used.
- The file replaces `GATEWAY_MODEL_ROUTES`: setting both is an error. `GATEWAY_MODEL_NAME` and `GATEWAY_CHAT_APP` are
  ignored.
- A new model can't use a price version that another model has used. The gateway doesn't start.
- Any mistake stops the gateway from starting. The message names the model and the setting, except for a repeated
  model and app pair or one model with two modes, which give a general configuration error.
- It holds no secrets, so it can be kept in version control. Keys and payment settings stay in the environment.

Without the file, `GATEWAY_MODEL_ROUTES` and `gateway prices set` work as before. For the price of a realtime or transcription model, use
`gateway prices set --model NAME --version VERSION --per-minute RATE`, for a speech model's, `--per-million-characters RATE`, and
for an image model's, `--per-image RATE`.
