# Documentation index

Repository maintainers own these documents. Update the affected contract, design,
and tests together when behavior changes. Verification status is in [Quality](QUALITY.md).

- [Architecture](../ARCHITECTURE.md): module boundaries and dependency direction.
- [How the gateway changes SDK requests](product-specs/sdk-alterations.md): every alteration, its reason and its flag.
- [The catalog file](product-specs/catalog.md): models, runner apps and prices in one place.
- [Realtime sessions](product-specs/realtime.md): live voice over `/v1/realtime`, limits and per-minute charges.
- [Text to speech](product-specs/speech.md): `/v1/audio/speech`, limits and charges by the character.
- [Transcription and translation](product-specs/transcription.md): `/v1/audio/transcriptions` and `/translations`, formats and charges by the minute.
- [Images](product-specs/images.md): `/v1/images/generations`, `/edits` and `/variations`, limits and charges by the image.
- [Embeddings, decisions, moderation and more](product-specs/text-endpoints.md): seven smaller endpoints, limits and charges.
- [Mock runners](../live-runner/mock/README.md): testing endpoints that no runner on the network serves yet.
- [The admin API](product-specs/admin-api.md): users, keys, balances, prices and requests, on a private port.
- [The portal](../portal/README.md): web pages for staff and customers, in two optional containers.
- [Compatibility](product-specs/compatibility.md): translated requests, output, and exclusions.
- [Backend guide](design-docs/backends.md): implement and inject a backend.
- [Decisions](design-docs/decisions.md): assumptions, tradeoffs, and revisit triggers.
- [Operations](OPERATIONS.md): configuration and troubleshooting.
- [Quality](QUALITY.md): current evidence and gaps.
- [Execution plans](exec-plans/index.md): work history and planning procedure.
- [Technical debt](exec-plans/tech-debt-tracker.md): remaining work.
- [References](references/index.md): checked upstream contracts and requested design sources.

- [Deployment scaffold](../deploy/README.md): standalone Compose stacks and operator prerequisites.
- [Livepeer backend](design-docs/livepeer.md): model routing, engine ownership, and paid stream semantics.

- [Users and accounting](design-docs/accounting.md): keys, retail/wholesale and reporting.

- [Extended generation contracts](product-specs/extended-generation.md): reasoning, sampling,
  structured output, citations, hosted search, interleaving and media.
- [Livepeer capability gaps](exec-plans/livepeer-capability-gaps.md): probe evidence and adapter work.

- [Models and Responses](product-specs/models-and-responses.md): metadata routing and stateless API contract.

- [Native inference direction](design-docs/native-inference-routing.md): vLLM, Ollama and SGLang; runner metadata, lean forwarding and accounting boundaries.

- [Live-runner bundle](../live-runner/README.md): candidate contract, pinned runtimes and readiness.
- [Native transport boundary](design-docs/native-transport-integration.md): implemented components and the NE dependency review chain.

- [Native inference contract](product-specs/native-inference.md): the default route mode, admission, forwarding and accounting.

- [Native model inputs](product-specs/native-inputs.md): image request examples and modality limits.
- [System One decisions](product-specs/system-one.md): decision models, SDK settings, rejected inputs and pricing.
