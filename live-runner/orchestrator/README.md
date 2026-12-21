# Livepeer node integration

The renderer produces `orchestrator.toml` and `runners.toml` for the digest-pinned node
in the image lock. Node source provenance is recorded there. This is the previously
published node candidate, not an assertion that it matches a newer local node checkout.

The configuration uses static registration, one single-shot runner, private runtime
and readiness URLs, explicit destination grants, and offchain operation. A grant names an IP
address, a subnet or IP:port, never a hostname, so the generated Compose network has a fixed subnet
(`172.16.236.0/24` unless `render.py --subnet` names another, `/28` or larger). The runtime takes its
11th address and readiness its 12th, and `RunnerGrants` and `HealthGrants` name those with their
ports. The runner and health URLs keep the names `runtime` and `readiness`: the node resolves them at
each connection and checks the address it gets against the grant.

The runner is written
`idle`, and changing it to ready requires operator acceptance: the gateway has no approval per runner, so
an idle registration and the offchain node bound to loopback are what keep a candidate from traffic.
No GPU deployment or end-to-end node acceptance was performed during scaffold creation. On
20 December 2026 a rendered vLLM bundle started on a node built from the lock's source commit, with a
CPU stand-in for the runtime: the node's health checks passed through readiness, and with the runner
set to `ready` in a copy, a request through the node reached the stand-in.

The locked node, built from `dfcf033`, reads `Listen = "0.0.0.0:8935"` and refuses an `unsafe@`
prefix. Node v1.0.13 refuses that address without the prefix, so when the lock moves to v1.0.13 the
renderer must write `unsafe@0.0.0.0:8935`, as the vLLM orchestrator project does.

The node polls the readiness observer. vLLM/SGLang must expose the configured model in
`/v1/models` and answer `/health`. Ollama must additionally report that exact installed
model digest in `/api/ps`; an installed-but-unloaded model is not ready.

Production/payment configuration is intentionally not generated here. Paid admission
must supply node identity, TLS/public ingress, signer/allocation configuration and
payment/cost acceptance separately. Do not treat the offchain node as a production
payment test. Node data is persisted at its image's application data directory.

Keep the node a generic proxy: do not add model schemas or protocol translation to it.
The renderer uses its opaque Metadata field and generic health/capacity mechanisms.
