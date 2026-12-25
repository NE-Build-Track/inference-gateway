#!/usr/bin/env bash
# Build the gateway's image, or the services you name; never publish implicitly. Compose pulls the rest.
# For the portals: scripts/build-images.sh portal-staff portal-customer
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose -f deploy/livepeer/gateway/compose.yaml build "${@:-gateway}"
