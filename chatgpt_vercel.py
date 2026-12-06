"""Vercel entry point for the public, read-only demo catalog."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
import json

import httpx
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from mcp.server.transport_security import TransportSecuritySettings

from chatgpt_plugin.server import MEDIA, build_server

DATA = Path(__file__).parent / "chatgpt_plugin" / "fixtures"


def catalog_fixture(request: httpx.Request) -> httpx.Response:
    if request.method != "GET":
        return httpx.Response(405)
    if request.url.path == "/api/products":
        return httpx.Response(200, json=json.loads((DATA / "catalog.json").read_text(encoding="utf-8")))
    if MEDIA.fullmatch(request.url.path):
        asset = DATA / "images" / request.url.path.rsplit("/", 1)[-1]
        if asset.is_file():
            return httpx.Response(200, content=asset.read_bytes(), headers={"Content-Type": "image/jpeg"})
    return httpx.Response(404)


hosts = ["127.0.0.1:*", "localhost:*"]
for key in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL", "AG_PLUGIN_VERCEL_HOST"):
    host = os.getenv(key, "")
    if host and all(ch.isalnum() or ch in ".-" for ch in host):
        hosts.append(host)
# Explicitly allow first-party connector origins; keep Host and Origin validation on.
client_origins = ["https://chatgpt.com", "https://claude.ai", "https://gemini.google.com"]
transport = TransportSecuritySettings(
    allowed_hosts=hosts,
    allowed_origins=client_origins + [f"https://{host}" for host in hosts if "*" not in host],
)
def create_app() -> FastAPI:
    mcp_app = build_server(transport=httpx.MockTransport(catalog_fixture), catalog_only=True).streamable_http_app(
        json_response=True, stateless_http=True, max_request_body_size=32768, transport_security=transport)


    @asynccontextmanager
    async def lifespan(_app):
        async with mcp_app.router.lifespan_context(mcp_app):
            yield


    app = FastAPI(title="Agent Guard Catalog Demo", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


    @app.get("/", response_class=HTMLResponse)
    async def demo_web():
        return (DATA.parent / "hosted.html").read_text(encoding="utf-8")


    @app.get("/health")
    async def health():
        return {"status": "ok", "catalog": "bundled-demo", "checkout": False}


    app.mount("/", mcp_app)
    return app


app = create_app()
