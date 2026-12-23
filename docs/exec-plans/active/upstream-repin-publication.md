# Upstream repin and image publication

Status, 23 December 2026: the repin is done and has moved on, to Builder Core `v0.4.3` from PyPI (22 December), Node
`7fafb26` and Batteries `3ce0471`. The five
`v0.4.0` images were pushed to Docker Hub that day. What remains is the runner bundle's own node image.
`v0.4.0` is incompatible with v0.3.0's images ([upgrading](../../OPERATIONS.md#upgrading-from-v030-to-v040)). The unticked items below are the open work; the rest is
the record of October's repin, with that month's versions.

Publish the next gateway, node and payment-stack images built on current dependencies:
Builder Core from NE-Build-Track `releases/m3`, and Node, Clearinghouse Batteries and the
Python SDK from `main` in the `livepeer/` organization. Publication goes to NE-Build-Track
infrastructure only; nothing is pushed to upstream Livepeer repositories.

## Acceptance

- The full suite passes on the repinned lockfile; native startup accepts the installed Core.
- Paid failover follows the documented policy: on, at most `LPB_MAX_PAID_ATTEMPTS` (2).
- The built gateway image contains the pinned Core and SDK; node and Clearinghouse binaries
  report their source commits.
- Paid native vLLM on the remote GPU host: Chat, Responses and Messages in JSON and SSE, image input,
  preserved backend errors, disconnects, overlap, ten sequential calls and runtime restart,
  with exact retail charges and wholesale reconciliation.
- Repository live suites run against the candidate; any failure is explained, not loosened.

## Work

- [x] Repin Core to `d3df806`; the lock now resolves SDK `livepeer/…@2017a80`.
- [x] Build Node `a4b68ed` and Batteries `d47d1ff` from `livepeer/`, passing `COMMIT`.
- [x] Keep paid failover on (`LPB_MAX_PAID_ATTEMPTS=2`, decided on `main`); an interim
      forced cap of 1 was dropped when merging `main`. Live paid failover between two
      orchestrators passed in the release candidate check.
- [x] `make check` and gateway image smoke.
- [x] Forwarded native errors carry `x-should-retry: false` (found during review; SDK contract tests).
- [x] Paid remote GPU acceptance and cleanup; see the [evidence](../../../live-runner/tests/m3-upstream-2026-10-29.md).
- [x] Commit, review and merge the gateway branch: PR #6, merged 29 October (`2d391af`).
- [x] Default ticket expected value 2e10 wei; signer caps tickets at 1e11 wei and fixed prices
      at $0.01. Paid checks served at 2.9% overpayment and refused coarse or over-priced terms
      before payment.
- [x] Compose image names match the registry repositories; `IMAGE_REGISTRY` and `IMAGE_TAG`
      select a published release.
- [x] Push all five images under one release tag: gateway, node, on-chain discovery,
      Clearinghouse and, since Builder Core `v0.2.0`, `inference-discovery` (livepeer/node `7fafb26`). Done on
      23 December 2026, on Docker Hub under `tztcloud`, which replaces `registry.livepeer.tools`; digests [below](#v040-images). October's history:
      The `m3-upstream-20261029` tag was never pushed. Releases moved to version tags instead:
      the gateway was published as `v0.2.0` (`sha256:1dc05620…`) and `v0.2.1` (`sha256:e145772b…`),
      but `inference-node` and `inference-clearinghouse` were not, so neither tag can be pulled
      whole. `v0.2.2` went out the same way: only the gateway (`sha256:d417cd74…`). On
      4 November 2026 the registry still had no `v0.2` node or Clearinghouse tag. Leave `v0.0.1` unchanged.
- [ ] Verify the complete released runner bundle (from the [native forwarding plan](../completed/native-inference-forwarding.md)).
- [ ] Update `live-runner/images.lock.json` with the published node digest; regenerate
      bundles. The lock still names the older node on `registry.livepeer.tools`, which didn't answer on 23 December. Node `7fafb26`
      needs other settings in the generated `orchestrator.toml` and Compose file, so test the bundle again with it. Then update the node-lock
      statements in `docs/product-specs/native-inference.md` and `live-runner/contract/README.md`.
- [x] On-chain ticket terms are configurable; rendering rejects a face value below the capped
      redemption gas cost (the previous fixed values cost 9.6 times the ticket to redeem).
- [x] Pin the example orchestrator's vLLM image by digest.
- [x] Advertise capacity 8 in the supported vLLM manifest; the renderer sets `--max-num-seqs`
      from capacity. A paid check passed at 8 concurrent streams; see the
      [capacity benchmark](../../../live-runner/tests/vllm-capacity-2026-10-29.md).
- [ ] Observe finality for the October winning tickets held by the private paid node.

## `v0.4.0` images

Built from `main` at `daa2d55`, for `linux/amd64`:

| Image | Source | Digest |
| --- | --- | --- |
| `tztcloud/inference-gateway` | `daa2d55` | `sha256:b24a8b33010f000151d9ef2a054f3d96e11801c2eda53b2c3056fa4bb09b8407` |
| `tztcloud/inference-node` | livepeer/node `7fafb26` | `sha256:0979cdfe9a43f44407ca17c8dc0e575dd3dcbd7ced0f1e8f4aa527be91d713b5` |
| `tztcloud/inference-discovery` | livepeer/node `7fafb26` | `sha256:4c34209c2deeaf7000681832a592f97a4019c2ffe58fee14dc6643d987657585` |
| `tztcloud/inference-onchain-discovery` | `75a71b5` | `sha256:e9a9544c20af55eab7e8531332db60e6c3a24e8c1a10031f19e7958ba97ed238` |
| `tztcloud/inference-clearinghouse` | Batteries `3ce0471` | `sha256:76cae03137fdf252ff385471c474640affb2191ebdb6abffee052724099fd80c` |

The gateway image passed `scripts/smoke-image.py`, and its source files match that commit. Pushing the other four created their
repositories as private; they must be public before anyone else can pull the release.

## Verification

`make check`: 532 passed, plus lint, formatting, strict typing and documentation checks.
`uv run python scripts/smoke-image.py` passed. Paid acceptance: every probe case passed. The
provider suite passed 10 of 12; the two failures are forced-tool semantics. The accounting
suite passed with forced-tool cases skipped. Remaining limitations are in the
[debt tracker](../tech-debt-tracker.md).
