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
export CHQARA_PUBLIC_URL="https://$PUBLIC_HOST/chqara" CRYPTO_PUBLIC_URL="https://$PUBLIC_HOST/crypto"
# აგენტი ისევე იქცევა, როგორც ლოკალურად (.env: AGENT_GUARD_JURY_MODE=0, PREAUTH_MODE=intent). ჟიურის რეჟიმი
# პასუხებს ჭრის და შაბლონურ პასუხებს აბრუნებს, ამიტომ აქ გამორთულია. ფული მაინც mock-ია.
export AGENT_GUARD_JURY_MODE="${AGENT_GUARD_JURY_MODE:-0}" PAYMENT_MODE=mock TBC_MODE=mock STORE_PAYMENT_MODE=mock
export PREAUTH_MODE="${PREAUTH_MODE:-intent}" STORE_SOLANA_CHECKOUT=0 STORE_SOLANA_PRIMARY=0 AUDIT_ANCHOR=0
# Solana Devnet: secret STORE_SOLANA_KEY = მაღაზიის store_wallet.json-ის შიგთავსი (64 ბაიტიანი JSON მასივი).
# არ არის მითითებული → Solana გამორთულია. გასაღები ლოგში არ იბეჭდება.
if [[ -n "${STORE_SOLANA_KEY:-}" ]]; then
    mkdir -p "$state/store/solana"
    (umask 077; printf '%s' "$STORE_SOLANA_KEY" > "$state/store/solana/store_wallet.json")
    unset STORE_SOLANA_KEY
    if wallet=$(python - "$state/store/solana/store_wallet.json" <<'PY'
import json, sys
from solders.keypair import Keypair
print(Keypair.from_bytes(bytes(json.load(open(sys.argv[1])))).pubkey())
PY
    ); then
        export SOLANA_WALLET_STORE_MAIN="$wallet" STORE_SOLANA_CHECKOUT=1 STORE_SOLANA_PRIMARY=1
        python - "$STORE_DATABASE_PATH" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as c:
    c.execute("CREATE TABLE IF NOT EXISTS store_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    c.execute("INSERT OR REPLACE INTO store_settings (key, value) VALUES ('solana_enabled', '1')")
PY
        printf 'Solana Devnet checkout on (store wallet %s)\n' "$wallet" >&2
    else
        rm -f "$state/store/solana/store_wallet.json"
        printf 'STORE_SOLANA_KEY is not a valid keypair; Solana stays off\n' >&2
    fi
fi
# Optional shared jury payer; source key is server-only and separate from the merchant.
unset SOLANA_DEMO_PAYER_WALLET
if [[ "$STORE_SOLANA_CHECKOUT" == 1 && -n "${STORE_DEVNET_DEMO_PAYER_KEY:-}" ]]; then
    keys="$state/devnet-keys"
    mkdir -p -m 700 "$keys"
    if payer=$(python - "$keys/payer.json" <<'PY_PAYER'
import json, os, sys
from solders.keypair import Keypair

kp = Keypair.from_bytes(bytes(json.loads(os.environ["STORE_DEVNET_DEMO_PAYER_KEY"])))
if str(kp.pubkey()) == os.environ["SOLANA_WALLET_STORE_MAIN"]:
    raise SystemExit("Jury payer must differ from the merchant wallet")
with os.fdopen(os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "w") as f:
    json.dump(list(bytes(kp)), f)
print(kp.pubkey())
PY_PAYER
    ); then
        export SOLANA_KEYS_DIR="$keys" SOLANA_DEMO_PAYER_WALLET="$payer"
        printf 'Optional jury payer configured for Devnet only
' >&2
    else
        rm -f "$keys/payer.json"
        printf 'Invalid Devnet jury payer; personal wallets stay available
' >&2
    fi
fi
unset STORE_DEVNET_DEMO_PAYER_KEY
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
