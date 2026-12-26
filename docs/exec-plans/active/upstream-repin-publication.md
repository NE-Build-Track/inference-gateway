# Upstream repin and image publication

Status, 25 December 2026: the repin is done and has moved on, to Builder Core `v0.5.0` from PyPI (24 December), Node
`7fafb26` and Batteries `3ce0471`. The gateway's
`v0.4.0` and `v0.5.0` images were pushed to Docker Hub on 23 December and `v0.6.0` on 25 December, and Compose now pulls the others
from their own publishers. What remains is the
runner bundle's own node image.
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
- [x] Publish the gateway's image, to Docker Hub under `tztcloud`; digests [below](#v040-images). This step used to list five images. The
      owner pointed out on 23 December 2026 that livepeer/node and Clearinghouse are published upstream, at the same
      commits, so Compose uses those. October's history:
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

## `v0.6.0` image

| Image | Source | Platforms | Digest |
| --- | --- | --- | --- |
| `tztcloud/inference-gateway:v0.6.0` | `773ac72` | amd64 | `sha256:d50e692dad6f8775ce64364fbe3631cd0b0e38dbdda123ab19e28a05e6ae8825` |

Its source files match its commit. Downloaded without signing in, it passed `scripts/smoke-image.py` and `scripts/smoke-livepeer.py`. The
[paid suites](../../../live-runner/tests/release-0.6.0-live-2026-12-25.md) ran before it was built, on an image from
`c236e0c`, with the same files in `src`. The portal's image isn't published; Compose builds it.

## `v0.5.0` image

| Image | Source | Platforms | Digest |
| --- | --- | --- | --- |
| `tztcloud/inference-gateway:v0.5.0` | `be1c190` | amd64 | `sha256:52def496ef2dbd55f1d253593a0c2fa8bfe009045b56a76c041ef301f1ec4e43` |

Its source files match its commit. Downloaded without signing in, it passed `scripts/smoke-image.py`. Before it was published, Anthropic SDKs 0.125.0
and 2.23.0 both worked against it. The other images are the same as for `v0.4.0`.

## `v0.4.0` images

| Image | Source | Platforms | Digest |
| --- | --- | --- | --- |
| `tztcloud/inference-gateway:v0.4.0` | `daa2d55` | amd64 | `sha256:b24a8b33010f000151d9ef2a054f3d96e11801c2eda53b2c3056fa4bb09b8407` |
| `tztcloud/livepeer-onchain-discovery`, by commit | `75a71b5` | amd64, arm64 | `sha256:b9570d6c6618f4cc4c554c54d0cb746c0be63ed3c7abb9460f7fbec9e64877a0` |
| `livepeer/node:v1.0.13`, published upstream | `7fafb26` | amd64, arm64 | `sha256:f89b233d7ce5a8d392412e0d9b01e42ecce598f2d2954ed25cb190fe55a84a34` |
| `livepeer/clearinghouse`, published upstream by commit | `3ce0471` | amd64, arm64 | `sha256:bf652832227f95c24c015e2aebc71a84fd865b864caaa662c83472df6a20f8a7` |

The gateway image passed `scripts/smoke-image.py`, and its source files match its commit.

## Verification

`make check`: 532 passed, plus lint, formatting, strict typing and documentation checks.
`uv run python scripts/smoke-image.py` passed. Paid acceptance: every probe case passed. The
provider suite passed 10 of 12; the two failures are forced-tool semantics. The accounting
suite passed with forced-tool cases skipped. Remaining limitations are in the
[debt tracker](../tech-debt-tracker.md).
