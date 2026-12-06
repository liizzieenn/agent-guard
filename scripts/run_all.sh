#!/usr/bin/env bash
# ყველა სერვისის ლოკალური გაშვება (Linux/macOS). Ctrl+C აჩერებს ყველას.
# Windows: scripts\run_all.ps1
set -euo pipefail
cd "$(dirname "$0")/.."
pids=()
cleanup() {
    if (( ${#pids[@]} )); then
        kill "${pids[@]}" 2>/dev/null || true
        wait "${pids[@]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
start() { "$@" & pids+=("$!"); }
start_store() {
    local dir="$1" port="$2"
    (cd "$dir" && exec python -m uvicorn server.app:create_app --factory --host 127.0.0.1 --port "$port") &
    pids+=("$!")
}
# „ყველაფრის“ ბარათით გადახდა ნამდვილ Flitt sandbox-ზე (გასაღებების გარეშე). mock-ისთვის:
#   STORE_PAYMENT_MODE=mock ./scripts/run_all.sh
export STORE_PAYMENT_MODE="${STORE_PAYMENT_MODE:-flitt}"
echo "Yvelaferi card payments: STORE_PAYMENT_MODE=$STORE_PAYMENT_MODE"
start python -m uvicorn mandate.api:app --port 8001
start python -m uvicorn firewall.api:app --port 8002
start python -m uvicorn payment_adapter.api:app --port 8003
start python -m uvicorn audit.api:app --port 8004
start python -m merchants.server store_a
start python -m merchants.server store_b
start python -m merchants.server store_c
start_store my-store 8000
start python -m merchants.my_store
start_store delivery-app 8012
start_store crypto-shop 8011
start python -m streamlit run ui/app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
cat <<'URLS'

  აგენტის UI     http://127.0.0.1:8501
  ყველაფერი      http://127.0.0.1:8000   (ადმინი: /admin.html)
  ჩქარა          http://127.0.0.1:8012   (ადმინი: /admin)
  Crypto Shop    http://127.0.0.1:8011
  Mandate/Firewall/Payment/Audit   http://127.0.0.1:8001-8004/docs
  Ctrl+C აჩერებს ყველას.
URLS
# Monitor all services without wait -n (not in macOS system Bash).
while :; do
    for pid in "${pids[@]}"; do
        if ! kill -0 "$pid" 2>/dev/null; then
            if wait "$pid"; then status=0; else status=$?; fi
            echo "Service process $pid exited (code $status); stopping stack." >&2
            exit 1
        fi
    done
    sleep 1
done
