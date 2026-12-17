# OpenAI Realtime: features and options

What OpenAI's realtime services offer, what the one realtime runner on the network supports, and which phase
of [the plan](../exec-plans/completed/realtime.md) brings each to the gateway. Read on 17 December 2026 from
OpenAI's documentation, the types in `openai` 3.52.0, and the runner's own OpenAPI document. OpenAI changes
this often: check the linked pages before building a later phase.

In the tables, **Runner** is `live/voice-agent` on `ai1.eliteencoder.net`, as its document states unless a row says tested.
The gateway relays a session's messages unchanged, except that it holds back events that carry MCP tools, so what works depends on the runner.

## The services

| Service | Address | What it is | Phase |
| --- | --- | --- | --- |
| Realtime conversation | `/v1/realtime` | Speech or text in, speech or text out, with tools. One session is one conversation | 1 |
| Realtime transcription | `/v1/realtime?intent=transcription` | Live audio in, text out, no assistant | 3 |
| Realtime translation | `/v1/realtime/translations` | Continuous interpretation. No turns and no `response.create` | 4 |
| [GPT-Live](https://developers.openai.com/api/docs/guides/live) | `/v1/live/sessions` | Full duplex: it listens while it speaks, and hands work to a separate backend model. A different protocol | Not planned |

## Ways to connect

| Transport | For | How | Runner | Phase |
| --- | --- | --- | --- | --- |
| [WebSocket](https://developers.openai.com/api/docs/guides/voice-websockets?api=realtime) | Servers | `GET /v1/realtime?model=…` with a Bearer key. Audio is base64 inside JSON events | Yes | 1 |
| WebSocket with a client secret | Browsers | `POST /v1/realtime/client_secrets` on a server, then the secret in the browser | Its own secrets | 2 |
| [WebRTC](https://developers.openai.com/api/docs/guides/voice-webrtc?api=realtime) | Browsers, phones | `POST /v1/realtime/calls` with an SDP offer. Audio on media tracks, events on the `oai-events` data channel | Yes | 4 |
| [SIP](https://developers.openai.com/api/docs/guides/voice-sip?api=realtime) | Phone calls | A trunk and webhooks, then `/v1/realtime/calls/{id}/accept`, `reject`, `refer`, `hangup` | No | Not planned |
| [Sideband](https://developers.openai.com/api/docs/guides/voice-server-controls?api=realtime) | Server control of a WebRTC or SIP call | A second WebSocket, `/v1/realtime?call_id=…` | No | With WebRTC |

## Two dialects

OpenAI replaced the beta protocol with the current one ([migration](https://developers.openai.com/api/docs/guides/realtime#beta-to-ga-migration)). Both are in use.

| | Current | Beta |
| --- | --- | --- |
| Told by | No beta header | `OpenAI-Beta: realtime=v1` |
| SDK | `client.realtime` | `client.beta.realtime` |
| Session settings | Nested, with `type: "realtime"` | Flat |
| Audio event | `response.output_audio.delta` | `response.audio.delta` |
| Transcript event | `response.output_audio_transcript.delta` | `response.audio_transcript.delta` |
| Text event | `response.output_text.delta` | `response.text.delta` |
| New item event | `conversation.item.added`, then `.done` | `conversation.item.created` |
| Client secret | `POST /v1/realtime/client_secrets` | `POST /v1/realtime/sessions` |

## Session options

A client sets these with `session.update`, which the gateway relays.

| Option (`session.…`) | Meaning | Runner |
| --- | --- | --- |
| `instructions` | The system prompt | Yes |
| `output_modalities` | `["audio"]`, which includes a transcript, or `["text"]` | Yes |
| `audio.input.format`, `audio.output.format` | PCM16 at 24 kHz, or G.711 μ-law or A-law at 8 kHz | Yes |
| `audio.output.voice`, `speed` | The voice, fixed once it has spoken, and its speed | Yes, 14 voices |
| `audio.input.turn_detection` | `server_vad` (`threshold`, `prefix_padding_ms`, `silence_duration_ms`, `idle_timeout_ms`), `semantic_vad` (`eagerness`), or `null` for push-to-talk. Both take `create_response` and `interrupt_response` | Yes, without `idle_timeout_ms`. Its `semantic_vad` only changes the silence it waits for |
| `audio.input.transcription` | Model, `language` or `languages`, `prompt`, `keywords`, `delay` | Always on; `language` only |
| `audio.input.noise_reduction` | Near or far field | Accepted, no effect |
| `tools`, `tool_choice` | Function tools and MCP servers | Functions only |
| `parallel_tool_calls`, `reasoning` | For reasoning models | Accepted, no effect |
| `max_output_tokens` | 1 to 4,096, or `inf` | Yes, to 32,768 |
| `truncation` | How old turns are dropped when the context fills | Accepted; it never shortens |
| `prompt` | A prompt template stored at OpenAI | Refused |
| `tracing` | OpenAI's trace dashboard | Accepted, no effect |
| `include` | Log probabilities of the transcript | Accepted, no effect |
| `model` | Set in the URL | Ignored: one model |

## Conversation features

| Feature | How | Runner |
| --- | --- | --- |
| Text input | `conversation.item.create` with `input_text` | Yes |
| Whole audio messages | `conversation.item.create` with `input_audio` | Yes |
| [Image input](https://developers.openai.com/api/docs/guides/realtime-conversations#image-inputs) | `input_image` in a user message | No |
| Interruption | The server stops its reply when the caller speaks. A WebSocket client also stops playback and sends `conversation.item.truncate` | Yes |
| Push-to-talk | `turn_detection: null`, then `input_audio_buffer.commit` and `response.create` | Yes |
| Function calls | `response.function_call_arguments.done`, then `function_call_output` and `response.create` | Yes, tested |
| [MCP tools](https://developers.openai.com/api/docs/guides/realtime-mcp) | The server calls the MCP server itself, with approvals | No |
| Responses outside the conversation | `response.create` with `conversation: "none"` and `metadata` | Yes, up to 4 at once; not tested |

## Events

Both lists are from `openai` 3.52.0, current dialect. The gateway relays them all, with one exception: unless the route sets
`allow_mcp`, it holds back a client event that carries an MCP tool. It also reads `response.done`, for token counts.

**Client (11):** `session.update`, `input_audio_buffer.append`, `.commit`, `.clear`, `output_audio_buffer.clear`,
`conversation.item.create`, `.retrieve`, `.truncate`, `.delete`, `response.create`, `response.cancel`. The runner
takes all 11.

**Server (45):**

| Group | Events |
| --- | --- |
| Session | `session.created`, `session.updated`, `conversation.created`, `rate_limits.updated`, `error` |
| Input audio | `input_audio_buffer.` `speech_started`, `speech_stopped`, `committed`, `cleared`, `timeout_triggered`, `dtmf_event_received` |
| Items | `conversation.item.` `created`, `added`, `done`, `retrieved`, `truncated`, `deleted` |
| Transcript of the caller | `conversation.item.input_audio_transcription.` `delta`, `segment`, `completed`, `failed` |
| Response | `response.` `created`, `done`, `output_item.added`, `output_item.done`, `content_part.added`, `content_part.done` |
| Response content | `response.` `output_text.delta`, `output_text.done`, `output_audio.delta`, `output_audio.done`, `output_audio_transcript.delta`, `output_audio_transcript.done`, `function_call_arguments.delta`, `function_call_arguments.done` |
| MCP | `mcp_list_tools.` `in_progress`, `completed`, `failed`; `response.mcp_call_arguments.delta`, `.done`; `response.mcp_call.in_progress`, `.completed`, `.failed` |
| Playback (WebRTC, SIP) | `output_audio_buffer.` `started`, `stopped`, `cleared` |

## Limits and prices at OpenAI

- A session lasts at most [60 minutes](https://developers.openai.com/api/docs/guides/realtime-conversations#session-lifecycle-events).
- One `input_audio_buffer.append` holds at most 15 MiB.
- Audio counts as one token for each 100 ms heard and each 50 ms spoken
  ([costs](https://developers.openai.com/api/docs/guides/voice-latency-cost?api=realtime)).

[Prices](https://developers.openai.com/api/docs/pricing) on 17 December 2026, in USD per million tokens:

| Model | Audio in | Audio out | Text in | Text out | Image in |
| --- | --- | --- | --- | --- | --- |
| `gpt-realtime-2.1` | 32 | 64 | 4 | 24 | 5 |
| `gpt-realtime-2.1-mini` | 10 | 20 | 0.60 | 2.40 | 0.80 |

Priced by the minute instead: `gpt-realtime-translate` $0.034, `gpt-live-transcribe` $0.017, and GPT-Live
$0.05 plus the backend model it calls. By the token counts above, `gpt-realtime-2.1` audio comes to about $0.02 a
minute heard and $0.08 a minute spoken, before text and the earlier turns that each reply reads again.

## Open-source servers that speak it

None was run for this plan. Each is a candidate for a network runner.

| Project | Realtime support it states |
| --- | --- |
| [Hugging Face speech-to-speech](https://github.com/huggingface/speech-to-speech) | WebSocket and WebRTC; speech recognition, model and voice can each be changed |
| [vLLM-Omni](https://docs.vllm.ai/projects/vllm-omni/en/latest/serving/realtime_openai_duplex_api/) | A subset of the current dialect; Qwen3-Omni only |
| [LocalAI](https://localai.io/docs/features/openai-realtime/) | WebSocket and WebRTC, through a pipeline of models |
| [Speaches](https://github.com/speaches-ai/speaches) | Realtime, including transcription only |

[LiteLLM](https://docs.litellm.ai/docs/realtime) is a gateway in front of several providers' realtime services, and
a useful comparison.
