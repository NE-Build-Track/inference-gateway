# Text to speech, paid, 23 December 2026

Fourteen paid requests with the OpenAI SDK (`openai` 3.52.0) to the network's Kokoro runner, through a gateway with prepaid
balances. The price was $0.80 for a million characters. Nothing was changed on the runner.

| Request | Result |
| --- | --- |
| 45 characters as `mp3`, `wav`, `pcm`, `opus`, `aac` and `flac` | Audio in each format, in 1 to 4 seconds |
| Voice `alloy`; `speed: 1.5` | Audio |
| 4,000 characters | `wav` 11.6 MB, 242 seconds of audio, in 63 seconds; `mp3` 3.9 MB in 35 seconds |
| An accented letter and an emoji | Audio; charged as 7 characters |
| 4,000 characters, the client leaving after the first piece | Charged in full |
| 4,096 characters | The runner's own 400: it takes 4,000. Not charged |
| An unknown voice | The runner's own 400. Not charged |
| 4,097 characters; `stream_format: "sse"`; too low a balance | Refused by the gateway, with no job |

**The books matched.** The charges add up to $0.0098936, the balance fell by exactly that, and no hold was left.

**Short texts lose money at this price.** The network charged $0.0000557 for each short request, including the two the runner
refused. At $0.80 that is the price of 70 characters. The 4,000-character texts cost $0.00025 and $0.00037, and sold for $0.0032.

The accounting database went from schema 7 to 8 with its 591 requests in place.

Not covered: audio that breaks off, and a runner that returns no audio. Only tests with fakes cover those.
