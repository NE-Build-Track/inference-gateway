# Transcription and translation, paid, 23 December 2026

Paid requests with the OpenAI SDK (`openai` 3.52.0) and plain HTTP to the network's Whisper large v3 runner, through a gateway
with prepaid balances. The price was $0.0018 a minute. The recordings were made with the network's Kokoro runner.

| Request | Result |
| --- | --- |
| 16 seconds of `mp3` as `json`, `text`, `srt`, `vtt` and `verbose_json` | Transcripts in 3 to 10 seconds |
| French, transcribed; then translated, as `json` and `srt` | French words; then English ones |
| `srt` and `vtt`, compared with what the runner writes itself | The same, byte for byte |
| 164, 328 and 508 seconds of `mp3`, the last 8.1 MB | `srt` in 27, 45 and 73 seconds |
| A file that isn't audio; an unknown format | The runner's own 400. Not charged |
| The client leaving after 0.8 seconds | Not charged |
| A 20 MB upload | 413, with no job |
| `stream`; word timestamps with `srt`; too low a balance | Refused by the gateway, with no job |

**The books matched.** The charges add up to $0.0361444, the balance fell by exactly that, and no hold was left.

**What the run found:**

- A 173-second `wav` got a 504 after 60 seconds. The gateway waited that long for the first byte, and a transcript sends none
  until it is finished. A transcript now has the whole request time, `GATEWAY_TIMEOUT_SECONDS`. The long recordings above ran after that.
- One `verbose_json` request got a 502 when the connection to the runner dropped. It wasn't charged, and four repeats passed.

**Very short recordings can lose money at this price.** The network charged $0.00008 to $0.00016 for each 5- to 16-second
recording, which is the price of 3 to 6 seconds. 328 seconds cost $0.00049 and sold for $0.0098.

Not covered: recordings longer than 508 seconds, which fit in 8 MiB only at a lower bit rate.
