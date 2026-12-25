# Verification

[Offline tests](../../tests/test_runner_bundle.py) run in `make check` and need no Docker,
GPU, model download or live network. They exercise all runtime renderers, exact model
identity and revision propagation, generated TOML, metadata bounds, candidate admission,
configuration fingerprint changes, schema/profile synchronization and readiness failures.

`make check` also lints/formats `live-runner/tooling`. The shared contract is included
in strict source typing. Compose configuration can be checked without starting services.

Still required before admission: real pinned-runtime startup; loaded-model identity;
JSON/SSE per endpoint; tool/schema and parser behavior where claimed; usage and cached
usage; native payload/header/status preservation through gateway and node; cancellation,
timeouts, malformed output, paid failures and accounting; verified stateless retention.
Record sanitized results by deployment revision. No evidence file should claim these
checks passed merely because the renderer or readiness observer succeeded.

The [27 October remote GPU run](gpu-acceptance-2026-10-27.md) records real offchain
acceptance for the three pinned runtime families, fixes found, backend gaps, persistent
model storage and the remaining node-image release dependency. It does not certify paid
settlement, all models or every provider feature.

The [Qwen3.8 follow-up](qwen38-followup-2026-10-27.md) adds adversarial schemas, combined
output/tool choices, tool-result follow-ups, deadlines/recovery, published candidate
images and four paid calls. Chain finality remains separate from observed costs.

The [vLLM release follow-up](vllm-release-2026-10-27.md) records recovery, fresh paid
gateway acceptance, signer discovery identity, final candidate images and cleanup.

The [upstream repin run](m3-upstream-2026-10-29.md) repeats paid native vLLM acceptance on
Core `releases/m3` and `livepeer/` Node, Batteries and SDK, with exact wholesale reconciliation.
The [capacity benchmark](vllm-capacity-2026-10-29.md) measures concurrency limits for the vLLM runner.
The [release candidate check](release-candidate-2026-10-29.md) repeats paid acceptance on the image
built from `main` and exercises paid failover between two orchestrators.
The [Clef backend comparison](clef-backends-2026-11-02.md) runs decisions and images through the gateway
on four backends, offchain, and records what each backend does with audio and video.
The [SDK run of 17 December](sdk-live-2026-12-17.md) passes the OpenAI, Anthropic and TypeSafe SDKs through paid
pass-through and translated routes, and the [realtime run](realtime-live-2026-12-17.md) holds paid voice sessions.
The [run of 20 December](sdk-live-2026-12-20.md) deploys the gateway from its README and passes every paid suite,
with the accounting test in full on Gemma. The [run of 22 December](one-schema-2026-12-22.md) gives the same
results on empty databases and Builder Core `1b26324`. The [run on release A](release-a-live-2026-12-22.md) repeats them
with prepaid customers, and adds a crash and a disconnect during a paid answer.
The [second realtime run](realtime-live-2026-12-22.md) holds paid voice sessions with prepaid customers, until the balance
runs out, and pays for sessions of a second app.
The [rerun after review](release-a-rerun-2026-12-22.md) repeats both, and adds zero holds and a locked ledger.
The [run on `main`](release-a-main-2026-12-23.md) repeats all of it on the merged code.
[Leaving a stream early](early-disconnects-2026-12-23.md) checks what a client that disconnects is charged.
[Text to speech](speech-live-2026-12-23.md) checks formats, long texts and charges by the character.
[Transcription and translation](transcription-live-2026-12-23.md) checks formats, subtitles, long recordings and charges by the minute.
[Release B1](release-b1-live-2026-12-23.md) runs everything the gateway sells for one customer, and the model lookup.

[Release 0.6.0](release-0.6.0-live-2026-12-25.md) runs the suites on Builder Core `v0.5.0`, and chats with the JavaScript SDK.


## Opt-in image acceptance

`probe_vision.py` submits synthetic red/blue PNGs with identical prompts to the direct
runtime and gateway. It checks semantic answers, JSON/SSE usage and invalid-image HTTP
errors for Chat, Responses and Messages. It sends paid requests when the gateway is paid;
it is not part of offline CI. It logs only classification, status, usage and request IDs.
Use an approved vision model and an owner-only file containing the gateway key:

```sh
uv run python live-runner/tests/probe_vision.py \
  --direct http://127.0.0.1:18100 --gateway http://127.0.0.1:18002 \
  --model qwen3.8-27b --key-file /private/path/test-key \
  --output live-runner/local/vision-results.json
```

The default pause between gateway submissions is 16 seconds for this single-slot test
setup's discovery refresh; it does not retry inference and is not a throughput test.
Offline HTTP tests separately assert image-byte preservation, usage/charges, backend
rejection and request-size limits without GPU access.

[Recorded image acceptance](vision-acceptance-2026-10-27.md) covers the exact pinned
vLLM/Qwen configuration and paid accounting; other modalities remain unverified.

[Metadata identity acceptance](metadata-identity-2026-10-27.md) verifies ordinary/proxy
transport and direct/aggregated discovery with an unmodified node.
