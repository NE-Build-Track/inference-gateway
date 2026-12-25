# Mock runners

These serve every endpoint without a GPU. They test what no runner on the network serves yet, and
`make run-portal` uses them, so that the [playground](../../portal/README.md#the-playground) can be tried for free. The models are fake, and nothing is paid. The rest is real:

| Part | `make check` | `make test-mock` |
| --- | --- | --- |
| The SDKs, the gateway, its prices and balances | Real | Real |
| Builder Core's engine and its HTTP calls | Real | Real |
| livepeer/node's orchestrator and discovery service | A stand-in lists the runners | Real, offchain, in Docker |
| The model | Mock | Mock |
| Payment on the network | None | None |

```sh
make test-mock   # About 15 seconds, on Linux. The first run downloads livepeer/node's image
```

`make test-mock` listens on loopback only, and removes its containers.

## How the mock stays close to the real thing

- **Requests** are checked against the parameters in the SDKs. An unknown field or a wrong type is a 400.
- **Uploads** are read by Python's standard library, not by the gateway's own reader, so the two must agree.
- **Answers** must match the SDK's response types. The mock checks them when it sends them, and the SDK when it receives them.
  Two real answers don't match OpenAI's own types, so their checks use a less strict client: a vector in base64, and the null
  `finish_reason` of a streamed completion.
- **`mock-chat`** repeats what it is sent, in Markdown. A token is a word. Embeddings are as alike as the words that two texts share.
- **`mock-image`** makes a picture that fades between two colours. The same words always give the same picture.
- **`mock-speech`** plays a note for each word, as WAV or raw samples. It refuses the other formats, which need an encoder.
- **`mock-whisper`** can't hear. It says how long the recording is, and measures that only for WAV.
- **`mock-voice`** holds a live call. It can't hear words either. It answers what is typed, or says how long somebody spoke, with a note
  for each word. It checks the events in both directions against the SDK's types.
- **`mock-flux`** has the fields and limits that the network's FLUX.2 klein runner documents.

A mock can't show how a real model behaves: its speed, its limits, or fields it ignores. Run a paid check when a runner appears.

## Making it misbehave

Put one of these in the prompt:

| Words | What happens |
| --- | --- |
| `[[fail]]` | HTTP 500. In a live call it hangs up |
| `[[none]]` | An answer without its images, results or usage. In speech it does nothing |
| `[[fewer]]`, `[[extra]]` | One image fewer, or more, than asked for |
| `[[large]]` | Images that don't compress, about 4 MB each |
| `[[slow 2]]` | Waits 2 seconds, or 2 seconds between the words of a stream |
| `[[refuse]]` | In a decision's question: the answer is a refusal |

## Adding an endpoint

1. Add its answer to `ANSWERS` in [runner.py](runner.py), built from the SDK's types, and its model to `MODELS`.
2. Add its price to `PRICES` in [network.py](network.py).
3. Add a check to `CHECKS` in [checks.py](checks.py). Both commands run it.
