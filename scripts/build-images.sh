#!/usr/bin/env bash
# Build the gateway's image; never publish implicitly. Compose pulls every other image.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose -f deploy/livepeer/gateway/compose.yaml build gateway
