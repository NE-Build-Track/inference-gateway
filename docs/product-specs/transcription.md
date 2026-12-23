# Transcription and translation

`POST /v1/audio/transcriptions` writes down what a recording says. `POST /v1/audio/translations` does the same in English.
Both work as in OpenAI's API.

```python
from openai import OpenAI

client = OpenAI(base_url="https://your-gateway/v1", api_key=gateway_key, max_retries=0)
with open("meeting.mp3", "rb") as recording:
    subtitles = client.audio.transcriptions.create(
        model="whisper-large-v3", file=recording, response_format="srt"
    )
```

## Formats

| `response_format` | The runner is asked for | The client gets |
| --- | --- | --- |
| `json`, the default, or `verbose_json` | The same | The runner's answer, unchanged |
| `text` | `json` | Its text |
| `srt` or `vtt` | `verbose_json` | Subtitles made from its segments |

**Why the gateway makes the last three itself:** customers pay for the length of the recording, and the network's Whisper
runner reports the length only in JSON. The gateway's text and subtitles are the same as the runner's own.

Every other field reaches the runner as sent, and the runner decides what it supports. The network's Whisper runner ignores
`timestamp_granularities`: it returns segments, and never single words.

## What is refused

These get an error before anything is paid:

- **An upload over 8 MiB**, with HTTP 413. That is Builder Core's limit; OpenAI takes 25 MB. It holds about 9 minutes of
  `mp3` at 128 kbit/s, or 3 minutes of 24 kHz `wav`. Compress a longer recording, or split it.
- **`stream: true`**. The runner ignores it and returns one answer, which a client that expects events can't read.
- **`timestamp_granularities` with `srt` or `vtt`**. OpenAI allows it only with `verbose_json`.
- **A form that two programs could read differently**, such as one with two models. The gateway and the runner must see the
  same request.
- **A model with no price by the minute**, or whose runners don't serve the endpoint.

## What it costs

A customer pays `per_minute` for the length of the recording, in whole seconds: `seconds * per_minute / 60`. The runner
measures the length, and silence counts.

The length isn't known until the answer arrives, so a [prepaid balance](../design-docs/accounting.md#prepaid-balances) holds
the price's own `hold`, $0.05 by default. A recording that costs more is still charged in full.

| What happens | The customer pays |
| --- | --- |
| The transcript arrives | The recording's length |
| The client leaves before it arrives | Nothing |
| The runner returns an error, or an answer without the length | Nothing |

**Long recordings.** The runner sends nothing until the transcript is finished, so it has the whole of
`GATEWAY_TIMEOUT_SECONDS`, 300 by default. The longest one [tested](../../live-runner/tests/transcription-live-2026-12-23.md), 508 seconds,
took 73.

**Very short recordings can lose money.** There is no minimum charge, and the network charged up to $0.00016 for a few
seconds. At $0.0018 a minute, that is the price of 6 seconds.

The network may still charge the operator when the customer pays nothing. A runner could report a wrong length: the gateway
refuses to charge more than a day, and checks nothing else.

`GET /admin/usage`, on the [private port](admin-api.md), reports `audio_seconds`.

## Configure a model

Give the model its runner app and a price, in the [catalog file](catalog.md):

```json
{
  "name": "whisper-large-v3",
  "app": "blueclaw/audio/whisper-large-v3",
  "price": {"version": "whisper-1", "per_minute": "0.0018"}
}
```

Its runner's metadata must declare `transcriptions`, `translations` or both, as in the
[published profiles](../../live-runner/contract/profiles.json). A model with a free runner is in the OpenAI model list, and in
no other. The fake backend writes no transcripts.
