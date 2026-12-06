#!/usr/bin/env bash
# Dedicated demo only. Bind internal services to loopback and keep money rails offline.
set -euo pipefail
cd "$(dirname "$0")/.."
for name in MANDATE_HMAC_KEY FIREWALL_HMAC_KEY ADAPTER_HMAC_KEY SERVICE_TOKEN UI_TOKEN; do
  value=${!name:-}
  if [[ ${#value} -lt 32 || "$value" == dev-* || "$value" == change-me* ]]; then
    printf 'Set a dedicated secret for %s\n' "$name" >&2
    exit 1
  fi
done
for name in AGENT_PUBLIC_HOST STORE_PUBLIC_HOST DELIVERY_PUBLIC_HOST CRYPTO_PUBLIC_HOST; do
  value=${!name:-}
  if [[ ! "$value" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}$ ]]; then
    printf 'Set a public hostname for %s\n' "$name" >&2
    exit 1
  fi
done
hosts=$(printf '%s\n' "$AGENT_PUBLIC_HOST" "$STORE_PUBLIC_HOST" "$DELIVERY_PUBLIC_HOST" "$CRYPTO_PUBLIC_HOST" | tr 'A-Z' 'a-z')
if [[ $(printf '%s\n' "$hosts" | sort -u | wc -l) -ne 4 ]]; then
  printf 'Agent, store, delivery and crypto need separate hostnames\n' >&2
  exit 1
fi
: "${ANTHROPIC_API_KEY:?Use a dedicated demo API key}"
state="${DEMO_DATA_DIR:-/state}"
mkdir -p "$state/store" "$state/uploads" "$state/delivery" "$state/crypto"
export AGENT_GUARD_DB="$state/agent_guard.db" STORE_DATABASE_PATH="$state/store/shop.sqlite3"
export STORE_UPLOADS_DIR="$state/uploads"
export STORE_PUBLIC_URL="https://$STORE_PUBLIC_HOST" MY_STORE_URL="$STORE_PUBLIC_URL"
export AGENT_GUARD_JURY_MODE=1 PAYMENT_MODE=mock TBC_MODE=mock STORE_PAYMENT_MODE=mock
export PREAUTH_MODE=cart STORE_SOLANA_CHECKOUT=0 STORE_SOLANA_PRIMARY=0 AUDIT_ANCHOR=0
export STORE_ADMIN_EMAIL='' STORE_ADMIN_PASSWORD=''
export CHQARA_DB="$state/delivery/chqara.sqlite3" CHQARA_ADMIN='' CRYPTO_DATA_DIR="$state/crypto"
export MANDATE_URL=http://127.0.0.1:8001 FIREWALL_URL=http://127.0.0.1:8002
export PAYMENT_URL=http://127.0.0.1:8003 AUDIT_URL=http://127.0.0.1:8004
export STORE_MAIN_MCP_URL=http://127.0.0.1:8104/mcp
pids=()
cleanup() {
    if (( ${#pids[@]} )); then
        kill "${pids[@]}" 2>/dev/null || true
        wait "${pids[@]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 0' INT TERM
start() { "$@" & pids+=("$!"); }
for spec in mandate:8001 firewall:8002 payment_adapter:8003 audit:8004; do
    start python -m uvicorn "${spec%:*}.api:app" --host 127.0.0.1 --port "${spec#*:}"
done
for merchant in store_a store_b store_c; do start python -m merchants.server "$merchant"; done
start python -m merchants.my_store
start python -m uvicorn server.app:create_app --factory --app-dir my-store --host 0.0.0.0 --port 8000
start python -m uvicorn server.app:create_app --factory --app-dir delivery-app --host 0.0.0.0 --port 8012
start python -m uvicorn server.app:create_app --factory --app-dir crypto-shop --host 0.0.0.0 --port 8011
start python -m streamlit run ui/app.py --server.headless true --server.address 0.0.0.0 --server.port 8501 --browser.serverAddress "$AGENT_PUBLIC_HOST"
wait -n
exit 1
