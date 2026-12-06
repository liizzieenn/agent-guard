#!/usr/bin/env bash
# Stage only the public demo. The rest of the project is never uploaded.
set -euo pipefail
cd "$(dirname "$0")/.."
target="$(mktemp -d "${TMPDIR:-/tmp}/agent-guard-catalog.XXXXXX")"
mkdir -p "$target/chatgpt_plugin/fixtures/images" "$target/common"
cp chatgpt_vercel.py "$target/app.py"
cp chatgpt_plugin/{__init__.py,server.py,catalog.html,hosted.html} "$target/chatgpt_plugin/"
cp chatgpt_plugin/fixtures/catalog.json "$target/chatgpt_plugin/fixtures/"
cp chatgpt_plugin/fixtures/images/*.jpg "$target/chatgpt_plugin/fixtures/images/"
cp common/{__init__.py,plugin_handoff.py} "$target/common/"
cat > "$target/requirements.txt" <<'REQ'
fastapi==0.165.2
mcp==2.3.0
Pillow==13.0.0
httpx==0.29.0
REQ
cat > "$target/vercel.json" <<'JSON'
{"$schema":"https://openapi.vercel.sh/vercel.json","framework":"fastapi"}
JSON
printf '%s\n' "$target"
