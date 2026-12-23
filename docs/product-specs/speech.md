# Text to speech

`POST /v1/audio/speech` turns text into audio, as OpenAI's API does. The gateway passes the request to a runner
unchanged and passes the audio back as it arrives.

```python
from openai import OpenAI

client = OpenAI(base_url="https://your-gateway/v1", api_key=gateway_key, max_retries=0)
with client.audio.speech.with_streaming_response.create(
    model="kokoro", voice="af_heart", input="The train leaves at nine."
) as speech:
    speech.stream_to_file("train.mp3")
```

The runner decides which voices, formats, speeds and lengths work, and its errors reach the client unchanged. The
network's Kokoro runner takes up to 4,000 characters, and [made all six of OpenAI's formats](../../live-runner/tests/speech-live-2026-12-23.md).

## What is refused

These get HTTP 400 before anything is paid:

- **`input` that is empty or longer than 4,096 characters**, OpenAI's own limit.
- **`stream_format: "sse"`.** The network's speech runner ignores it and returns plain audio, which a client that
  expects events can't read. Audio is streamed without it.
- **A model with no price by the character**, or whose runners don't make speech.

Custom voices aren't offered.

## What it costs

A customer pays for the characters of `input`, at the model's `per_million_characters`. An accented letter is one
character; some emoji are several. `instructions` isn't counted.

The whole charge is known before the request starts, so a [prepaid balance](../design-docs/accounting.md#prepaid-balances)
must cover it, and that is what is held.

| What happens | The customer pays |
| --- | --- |
| All the audio arrives | The whole text |
| The client leaves after the audio starts | The whole text: the runner already has it |
| The client leaves before the audio starts | Nothing |
| The runner returns an error, no audio, or JSON instead of audio | Nothing |
| The audio breaks off | Nothing |

The network may still charge the operator when the customer pays nothing. Reports count such a request as unresolved.

**Very short texts can lose money.** There is no minimum charge, and on 23 December 2026 the network charged $0.0000557 for
even the shortest request. At $0.80 for a million characters, that is the price of 70 characters.

## Configure a speech model

Give the model its runner app and a price, in the [catalog file](catalog.md):

```json
{
  "name": "kokoro",
  "app": "blueclaw/speech/kokoro",
  "price": {"version": "kokoro-1", "per_million_characters": "0.80"}
}
```

Its runner's metadata must declare the `speech` endpoint, as in the
[published profiles](../../live-runner/contract/profiles.json). A speech model with a free runner is in the OpenAI model
list, and in no other. The fake backend makes no speech.
