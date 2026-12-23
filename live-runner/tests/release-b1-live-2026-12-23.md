# Release B1, paid, 23 December 2026

One prepaid customer used everything the gateway sells on the network's current runners, with the OpenAI (`openai` 3.52.0)
and Anthropic (`anthropic` 0.125.0) SDKs, on the commit that added the model lookup.

| Request | Result |
| --- | --- |
| `models.retrieve` for each model in the caller's list, in both SDKs | The same model, in that SDK's format |
| `models.retrieve` for an unknown name; for the speech model from the Anthropic SDK | 404 as that SDK's `NotFoundError` |
| Qwen: chat, streamed chat, a tool call, Responses, Messages | Right answers |
| Gemma: chat, streamed chat, a tool call, Responses | Right answers. Its runner doesn't offer Messages, so that is a 400 |
| Speech, transcription, subtitles, translation | Passed |
| A voice session over the Realtime API | Spoke a reply |

**The books matched.** The 17 requests that reached a model were charged $0.004023533, the balance fell by exactly that,
and no hold was left.

Three of the first requests got a 503, "runner at capacity", because the run sent 15 at once. They weren't charged, and
passed when sent one after another.

Not covered: decisions, as no Clef runner was available. Most of the network's own costs had not been reported when the
books were checked.
