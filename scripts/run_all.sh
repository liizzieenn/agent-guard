#!/usr/bin/env bash
# ყველა სერვისის ლოკალური გაშვება. Ctrl+C აჩერებს ყველას.
set -euo pipefail
cd "$(dirname "$0")/.."
trap 'kill 0' EXIT
uvicorn mandate.api:app --port 8001 &
uvicorn firewall.api:app --port 8002 &
uvicorn payment_adapter.api:app --port 8003 &
uvicorn audit.api:app --port 8004 &
STORE=store_a python -m merchants.server &
STORE=store_b python -m merchants.server &
streamlit run ui/app.py --server.port 8501 &
wait
