#!/usr/bin/env bash
# ყველა სერვისის ლოკალური გაშვება (Linux/macOS). Ctrl+C აჩერებს ყველას.
# Windows: scripts\run_all.ps1
set -euo pipefail
cd "$(dirname "$0")/.."
trap 'kill 0' EXIT
# „ყველაფრის“ ბარათით გადახდა ნამდვილ Flitt sandbox-ზე (გასაღებების გარეშე). mock-ისთვის:
#   STORE_PAYMENT_MODE=mock ./scripts/run_all.sh
export STORE_PAYMENT_MODE="${STORE_PAYMENT_MODE:-flitt}"
echo "Yvelaferi card payments: STORE_PAYMENT_MODE=$STORE_PAYMENT_MODE"
python -m uvicorn mandate.api:app --port 8001 &
python -m uvicorn firewall.api:app --port 8002 &
python -m uvicorn payment_adapter.api:app --port 8003 &
python -m uvicorn audit.api:app --port 8004 &
python -m merchants.server store_a &
python -m merchants.server store_b &
python -m merchants.server store_c &
(cd my-store && python -m uvicorn server.app:create_app --factory --port 8000) &   # ანრის მაღაზია „ყველაფერი"
python -m merchants.my_store &   # მისი connector ჩვენი აგენტისთვის (8104)
(cd delivery-app && python -m uvicorn server.app:create_app --factory --port 8010) &   # „ჩქარა“: მიტანა და ტაქსი
(cd crypto-shop && python -m uvicorn server.app:create_app --factory --port 8011) &    # კრიპტოს მაღაზია
python -m streamlit run ui/app.py --server.port 8501 --server.headless true &
sleep 3
cat <<'URLS'

  აგენტის UI     http://127.0.0.1:8501
  ყველაფერი      http://127.0.0.1:8000   (ადმინი: /admin.html)
  ჩქარა          http://127.0.0.1:8010   (ადმინი: /admin)
  Crypto Shop    http://127.0.0.1:8011
  Mandate/Firewall/Payment/Audit   http://127.0.0.1:8001-8004/docs
  Ctrl+C აჩერებს ყველას.
URLS
wait
