#!/usr/bin/env bash
# Cloudflare Containers: ყველა სერვისი ერთ კონტეინერში, ერთ საჯარო მისამართზე (ბილიკებით).
# Worker (cloudflare/worker.js) მოთხოვნებს პორტების მიხედვით ანაწილებს:
#   /           → Agent Guard (Streamlit, 8501)
#   /yvelaferi  → „ყველაფერი“ (8000) · /chqara → „ჩქარა“ (8012) · /crypto → Crypto Shop (8011)
# ფულის რეალური არხები გამორთულია (mock ბარათი). ANTHROPIC_API_KEY მოდის Cloudflare-ის secret-იდან.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${ANTHROPIC_API_KEY:?Set the ANTHROPIC_API_KEY secret in Cloudflare (wrangler secret put ANTHROPIC_API_KEY)}"
: "${PUBLIC_HOST:?PUBLIC_HOST is set by the Worker}"

# შიდა ხელმოწერის გასაღებები: თუ secret-ად არ არის მიცემული, კონტეინერის ყოველ ჩართვაზე შემთხვევითი.
rand() { python -c 'import secrets; print(secrets.token_urlsafe(48))'; }
for name in MANDATE_HMAC_KEY FIREWALL_HMAC_KEY ADAPTER_HMAC_KEY SERVICE_TOKEN UI_TOKEN; do
  value=${!name:-}
  if [[ ${#value} -lt 32 ]]; then export "$name=$(rand)"; fi
done

state="${DEMO_DATA_DIR:-/state}"
mkdir -p "$state/store" "$state/uploads" "$state/delivery" "$state/crypto"
export AGENT_GUARD_DB="$state/agent_guard.db" STORE_DATABASE_PATH="$state/store/shop.sqlite3"
export STORE_UPLOADS_DIR="$state/uploads"
# მაღაზიის საჯარო მისამართი (ბრაუზერისთვის); აგენტი და connector მას შიგნიდან მიმართავენ.
export STORE_PUBLIC_URL="https://$PUBLIC_HOST/yvelaferi" MY_STORE_URL="http://127.0.0.1:8000"
export AGENT_GUARD_JURY_MODE=1 PAYMENT_MODE=mock TBC_MODE=mock STORE_PAYMENT_MODE=mock
export PREAUTH_MODE=cart STORE_SOLANA_CHECKOUT=0 STORE_SOLANA_PRIMARY=0 AUDIT_ANCHOR=0
export STORE_ADMIN_EMAIL="${STORE_ADMIN_EMAIL:-}" STORE_ADMIN_PASSWORD="${STORE_ADMIN_PASSWORD:-}"
export CHQARA_DB="$state/delivery/chqara.sqlite3" CHQARA_ADMIN="${CHQARA_ADMIN:-}" CRYPTO_DATA_DIR="$state/crypto"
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
start python -m uvicorn server.app:create_app --factory --app-dir my-store --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'
start python -m uvicorn server.app:create_app --factory --app-dir delivery-app --host 0.0.0.0 --port 8012 --proxy-headers --forwarded-allow-ips='*'
start python -m uvicorn server.app:create_app --factory --app-dir crypto-shop --host 0.0.0.0 --port 8011 --proxy-headers --forwarded-allow-ips='*'
start python -m streamlit run ui/app.py --server.headless true --server.address 0.0.0.0 --server.port 8501 \
    --browser.serverAddress "$PUBLIC_HOST" --browser.serverPort 443 --server.enableCORS false
# რომელიმე სერვისი თუ გაჩერდა, კონტეინერი ჩერდება და Worker მას თავიდან ჩართავს (wait -n macOS-ის bash-ში არ არის)
while :; do
    for pid in "${pids[@]}"; do
        if ! kill -0 "$pid" 2>/dev/null; then
            printf 'service %s stopped; restarting container\n' "$pid" >&2
            exit 1
        fi
    done
    sleep 2
done
