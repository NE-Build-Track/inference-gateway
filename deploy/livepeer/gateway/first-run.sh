#!/usr/bin/env bash
# One-time bootstrap of the grant that pays for the gateway (see deploy/livepeer/README.md).
# Creates a funded grant in Batteries, then writes GATEWAY_TENANT_ID (the grant's id) and
# GATEWAY_ALLOTMENT_USD into deploy/livepeer/gateway/.env. The gateway allots that amount to its one
# engine actor when it first starts. Requires the clearinghouse service to be healthy.
set -euo pipefail
cd "$(dirname "$0")"
AMOUNT_USD="${1:?Usage: deploy/livepeer/gateway/first-run.sh GRANT_USD [GATEWAY_ALLOTMENT_USD] (creates a funded grant)}"
# What the gateway's actor is allotted from the grant. The default is all of it, which leaves nothing
# for the capability probes or anything else that pays from this grant: pass less to keep some back.
ALLOTMENT_USD="${2:-$AMOUNT_USD}"
ENV_FILE=.env
[ -f "$ENV_FILE" ] || { echo "copy .env.example to .env first" >&2; exit 1; }
# A value: the untouched example line is "GATEWAY_TENANT_ID=", and a comment is no value.
if grep -qE '^GATEWAY_TENANT_ID=[^[:space:]#]' "$ENV_FILE"; then
  echo "GATEWAY_TENANT_ID is already set in $ENV_FILE; refusing to create another grant" >&2
  exit 1
fi
ch() { docker compose -f compose.yaml --profile payment-stack exec -T clearinghouse clearinghouse --db-path /data/clearinghouse.db "$@"; }
echo "creating grant (\$$AMOUNT_USD)…"
GRANT_JSON=$(ch grant create --name EndpointGateway --sponsor EndpointGateway --amount-usd "$AMOUNT_USD" --status active)
GRANT_ID=$(printf '%s' "$GRANT_JSON" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("id") or d["grant"]["id"])')
echo "grant $GRANT_ID"
python3 - "$ENV_FILE" "$GRANT_ID" "$ALLOTMENT_USD" <<'PY'
import re, sys, pathlib
path, grant, amount = sys.argv[1:]
text = pathlib.Path(path).read_text()
def put(name, value):
    global text
    line = f"{name}={value}"
    text, n = re.subn(rf"^{name}=.*$", line, text, flags=re.M)
    if n == 0:
        text += f"\n{line}\n"
put("GATEWAY_TENANT_ID", grant)
put("GATEWAY_ALLOTMENT_USD", amount)
pathlib.Path(path).write_text(text)
PY
chmod 600 "$ENV_FILE"
echo "wrote GATEWAY_TENANT_ID=$GRANT_ID and GATEWAY_ALLOTMENT_USD=$ALLOTMENT_USD to $ENV_FILE"
echo "now: docker compose -f deploy/livepeer/gateway/compose.yaml up -d discovery gateway"
