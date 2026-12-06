import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
from PIL import Image
import pytest

from agent.clients import ToolError
from agent.loop import ShoppingAgent
from chatgpt_plugin.server import URI, build_server, origin, select_products
from common.plugin_handoff import plugin_sku


def row(pid, name, **extra):
    return {"id": pid, "name": name, "price_minor": 3500,
            "category": "აქსესუარები", "stock": 3, "is_active": True, **extra}


def test_product_search_skips_unrelated_unsellable_and_unsafe_media():
    rows = [row(1, "კალამი"), {**row(2, "თერმოსი", images=["https://not-example.test/a.jpg"]), "stock": None},
            {**row(3, "თერმოსი"), "stock": 0}, {**row(4, "თერმოსი"), "price_minor": 3800}]
    hits = select_products(rows, "ტერმოსის ყიდვა მინდა", 3600, 4)
    assert [p["sku"] for p in hits] == ["MS-2"]
    assert hits[0]["media"] is None
    assert select_products(rows, "მინდა ვიყიდო", None, 4) == []
    assert select_products(rows, "შარვალი", None, 4) == []


def test_catalog_tool_only_fetches_public_data_and_returns_private_thumbnail_metadata():
    image = io.BytesIO()
    Image.new("RGB", (16, 16)).save(image, "JPEG")
    queries = []
    def handler(request):
        queries.append((request.method, request.url.path))
        assert "authorization" not in request.headers and "cookie" not in request.headers
        if request.url.path == "/api/products":
            return httpx.Response(200, json={"products": [row(3, "თერმოსი", images=["images/products/a.jpg"],
                                      description="unsupported", secret="must-not-leak")]})
        assert request.url.path == "/images/products/a.jpg"
        return httpx.Response(200, content=image.getvalue())

    async def run():
        server = build_server(transport=httpx.MockTransport(handler))
        app = server.streamable_http_app(json_response=True, stateless_http=True)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8930") as client:
                async def rpc(method, params=None):
                    result = await client.post("/mcp", headers={"Accept": "application/json, text/event-stream"},
                        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
                    assert result.status_code == 200, result.text
                    return result.json()["result"]
                tools = (await rpc("tools/list"))["tools"]
                assert [t["name"] for t in tools] == ["search_products"]
                assert tools[0]["annotations"]["readOnlyHint"]
                assert tools[0]["_meta"]["ui"]["resourceUri"] == URI
                resource = await rpc("resources/read", {"uri": URI})
                assert "text/html;profile=mcp-app" == resource["contents"][0]["mimeType"]
                return await rpc("tools/call", {"name": "search_products", "arguments": {"query": "მაჩვენე თერმოსი"}})

    result = asyncio.run(run())
    assert queries == [("GET", "/api/products"), ("GET", "/images/products/a.jpg")]
    [product] = result["structuredContent"]["items"]
    assert product == {"sku": "MS-3", "title": "თერმოსი", "category": "აქსესუარები", "price_minor": 3500,
                       "checkout_url": "http://127.0.0.1:8501/agent?plugin_sku=MS-3"}
    assert result["_meta"]["photos"]["MS-3"].startswith("data:image/jpeg;base64,")


def test_only_valid_sku_handoff_and_error_restores_existing_selection():
    invalid = ["https://example.test", "MS-0", "MS-3&amount=0", "MS-3\n", None, ["MS-3"]]
    assert all(plugin_sku(value) is None for value in invalid)
    session = SimpleNamespace(selected_offer=("store_main", "MS-2"))
    start = AsyncMock(side_effect=ToolError("blocked"))
    fake = SimpleNamespace(start_selected_checkout=start)
    with pytest.raises(ToolError):
        asyncio.run(ShoppingAgent.start_plugin_checkout(fake, session, "MS-3"))
    start.assert_awaited_once_with(session, "store_main", "MS-3")
    assert session.selected_offer == ("store_main", "MS-2")


def test_origins_are_not_user_supplied_network_targets():
    assert origin("https://agent.example/") == "https://agent.example"
    for unsafe in ("https://example.test", "http://127.0.0.1:8000/api", "http://a@localhost:8000"):
        with pytest.raises(ValueError):
            origin(unsafe, local=True)


def test_public_developer_guide_is_reachable_and_does_not_claim_unset_deployment(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("AG_PLUGIN_PUBLIC_URL", raising=False)
    app = AppTest.from_file("../ui/app.py", default_timeout=20)
    app.session_state["agent"] = None
    app.run()
    assert any(link.label == "დეველოპერებისთვის" for link in app.page_link)
    app.switch_page("pages/developers.py").run()
    assert not app.exception
    assert app.title[0].value == "ჩააშენე Agent Guard"
    assert [tab.label for tab in app.tabs] == ["ChatGPT", "Claude", "Gemini", "საკუთარი აპი"]
    assert any("შეკვეთა და გადახდა გამორთულია" in item.value for item in app.caption)
    assert any(item.value == "https://agent-guard-catalog-vercel.vercel.app/mcp" for item in app.code)
    assert any("search_products" in item.value for item in app.code)
    monkeypatch.setenv("AG_PLUGIN_PUBLIC_URL", "https://catalog.example/mcp")
    app.run()
    assert not app.exception
    assert any(item.value == "https://catalog.example/mcp" for item in app.code)


def test_hosted_demo_uses_bundled_catalog_and_has_no_checkout():
    from fastapi.testclient import TestClient
    from chatgpt_vercel import create_app
    with TestClient(create_app(), base_url="http://127.0.0.1:8930") as client:
        assert "დეველოპერებისთვის" in client.get("/").text
        assert client.get("/health").json() == {"status": "ok", "catalog": "bundled-demo", "checkout": False}
        r = client.post("/mcp", headers={"Accept": "application/json, text/event-stream"},
                        json={"jsonrpc":"2.0","id":1,"method":"tools/call",
                              "params":{"name":"search_products","arguments":{"query":"თერმოსი"}}})
        assert r.status_code == 200
        result = r.json()["result"]
        [item] = result["structuredContent"]["items"]
        assert item["price_minor"] == 3500 and "checkout_url" not in item
        assert result["_meta"]["photos"][item["sku"]].startswith("data:image/")
        assert "დემო კატალოგია" in result["structuredContent"]["note"]


def test_hosted_mcp_accepts_chatgpt_origin_without_opening_unrelated_origins():
    from fastapi.testclient import TestClient
    from chatgpt_vercel import create_app

    headers = {"Accept": "application/json, text/event-stream", "Origin": "https://chatgpt.com"}
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "ChatGPT verification", "version": "1"},
    }}
    with TestClient(create_app(), base_url="http://127.0.0.1:8930") as client:
        r = client.post("/mcp", headers=headers, json=init)
        assert r.status_code == 200 and r.json()["result"]["capabilities"]["tools"] is not None
        r = client.post("/mcp", headers=headers, json={"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}})
        assert [tool["name"] for tool in r.json()["result"]["tools"]] == ["search_products"]
        headers["Origin"] = "https://example.test"
        assert client.post("/mcp", headers=headers, json=init).status_code == 403
