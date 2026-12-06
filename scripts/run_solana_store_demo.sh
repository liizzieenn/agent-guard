#!/usr/bin/env bash
# Separate DBs, loopback ports, and Devnet-only rails. Does not modify the primary demo.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
PYTHON=${2:-python3}
RUN=${1:?Pass a fresh private demo work directory}
mkdir -p "$RUN"
RUN=$(cd "$RUN" && pwd)
chmod 700 "$RUN"
test "$RUN" != "$ROOT"
if [ ! -d "$RUN/my-store/server" ]; then
  git archive origin/magazia my-store | tar -x -C "$RUN"
fi
mkdir -p "$RUN/store-data" "$RUN/ui-data"
export STORE_DATABASE_PATH="$RUN/store-data/store.sqlite3"
export STORE_PUBLIC_URL=http://localhost:8800 STORE_PAYMENT_MODE="${STORE_PAYMENT_MODE:-flitt}"
export AGENT_GUARD_DB="$RUN/ui-data/agent_guard.sqlite3"
export STORE_SOLANA_CHECKOUT=1 AGENT_GUARD_JURY_MODE=1 TBC_MODE=mock PAYMENT_MODE=mock PREAUTH_MODE=cart
export MY_STORE_URL="$STORE_PUBLIC_URL"
export MANDATE_URL=http://127.0.0.1:8801 FIREWALL_URL=http://127.0.0.1:8802
export PAYMENT_URL=http://127.0.0.1:8803 AUDIT_URL=http://127.0.0.1:8804
export STORE_MAIN_MCP_URL=http://127.0.0.1:8814/mcp
export SOLANA_RPC_URL=https://api.devnet.solana.com STORE_SOLANA_RPC_URL=https://api.devnet.solana.com
export SOLANA_LAMPORTS_PER_GEL=100000
export SOLANA_KEYS_DIR="${SOLANA_KEYS_DIR:-$ROOT/.solana/keys}"
export SOLANA_WALLET_STORE_MAIN="$(
  cd "$RUN/my-store"
  "$PYTHON" - <<'PY'
import os
from pathlib import Path
from server.db import connect, init_db
from server.solana_pay import StoreSolana
path = Path(os.environ["STORE_DATABASE_PATH"])
init_db(path)
with connect(path) as db:
    db.execute("UPDATE store_settings SET value = '1' WHERE key = 'solana_enabled'")
    db.execute("UPDATE store_settings SET value = '100000' WHERE key = 'solana_lamports_per_gel'")
print(StoreSolana(path.parent).address)
PY
)"
pids=()
cleanup() { if [ "${#pids[@]}" -gt 0 ]; then kill "${pids[@]}" 2>/dev/null || true; fi; }
trap cleanup EXIT
trap 'exit' TERM INT
start() { "$@" & pids+=($!); }
start "$PYTHON" -m uvicorn server.app:create_app --factory --app-dir "$RUN/my-store" --port 8800
start "$PYTHON" -m uvicorn mandate.api:app --port 8801
start "$PYTHON" -m uvicorn firewall.api:app --port 8802
start "$PYTHON" -m uvicorn payment_adapter.api:app --port 8803
start "$PYTHON" -m uvicorn audit.api:app --port 8804
start "$PYTHON" -c 'from merchants.my_store import build_my_store; build_my_store().run(transport="streamable-http", port=8814)'
start "$PYTHON" -m streamlit run ui/app.py --server.address 127.0.0.1 --server.port 8851 --server.headless true
printf '%s\n' 'Agent Guard Devnet: http://localhost:8851/ ; storefront: http://localhost:8800/'
wait
