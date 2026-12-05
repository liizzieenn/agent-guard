#!/usr/bin/env bash
# ყველა სერვისის ლოკალური გაშვება (Linux/macOS). Ctrl+C აჩერებს ყველას.
# Windows: scripts\run_all.ps1
set -euo pipefail
cd "$(dirname "$0")/.."
trap 'kill 0' EXIT
python -m uvicorn mandate.api:app --port 8001 &
python -m uvicorn firewall.api:app --port 8002 &
python -m uvicorn payment_adapter.api:app --port 8003 &
python -m uvicorn audit.api:app --port 8004 &
python -m merchants.server store_a &
python -m merchants.server store_b &
python -m http.server 8000 --bind 127.0.0.1 --directory landing &
python -m streamlit run ui/app.py --server.port 8501 --server.headless true &
wait
