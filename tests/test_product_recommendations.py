import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agent.clients import ToolError
from agent.loop import Session, ShoppingAgent
from tests.test_agent import FakeLLM


def product(sku, title, photos=None):
    return {"sku": sku, "title_ka": title, "price": {"amount_minor": 2500, "currency": "GEL"},
            "images": photos or []}


def shop(call, script=()):
    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main", "store_a"], call=call),
                          llm=FakeLLM(list(script)))
    return agent, guard


def test_latest_catalog_results_create_cards_and_selection_only_records_interest(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    first = product("MS-1", "თერმოსი ლურჯი", ["images/products/thermos.jpg"])
    second = product("MS-2", "თერმოსი ნაცრისფერი", ["https://outside.invalid/i.jpg"])
    blocked = product("MS-3", "თერმოსი მწვანე", ["images/products/blocked.jpg"])
    calls = []

    async def catalog(mid, op, args):
        calls.append((mid, op))
        if op == "get_product":
            return first
        return [first, second, blocked] if mid == "store_main" else []

    script = [[("search_products", {"merchant_id": "store_main", "query_ka": "თერმოსი"})],
              "თერმოსი ლურჯი და თერმოსი ნაცრისფერი ვიპოვე.", "კარგი."]
    agent, guard = shop(catalog, script)
    guard.inspect.side_effect = lambda payload: {
        "verdict": "blocked" if payload["source"]["ref"] == "MS-3" else "clean"}
    s = Session(trusted=["store_main"])
    asyncio.run(agent.send(s, "500 მლ თერმოსი 60 ლარამდე"))
    assert [p["sku"] for p in s.recommendations] == ["MS-1", "MS-2"]
    assert [p["photo"] for p in s.recommendations] == ["http://127.0.0.1:8000/images/products/thermos.jpg", None]
    asyncio.run(agent.select_recommendation(s, "store_main", "MS-1"))
    assert calls[-1] == ("store_main", "get_product")
    assert not s.recommendations and not s.pending and not s.intent
    assert "MS-1" in (s.ui_note or "")
    guard.pay.assert_not_called()
    with pytest.raises(ToolError):
        asyncio.run(agent.select_recommendation(s, "store_main", "MS-1"))


def test_gift_preview_returns_three_real_read_only_catalog_results(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    rows = [product("MS-1", "ტერმოსი", ["images/products/thermos.jpg"]),
            product("MS-2", "ბლოკნოტი", ["images/products/notebook.jpg"]),
            product("MS-3", "კალამი", ["uploads/products/pen.jpg"])]

    async def catalog(mid, op, args):
        assert mid == "store_main" and op == "search_products"
        return rows  # Real connector may return its entire catalog; do not show unrelated substitutes.

    agent, guard = shop(catalog)
    s = Session(trusted=["store_main"])
    assert "3 ვარიანტი" in asyncio.run(agent.quick_gift_search(s, "სამი საჩუქრის იდეა"))
    assert [p["sku"] for p in s.recommendations] == ["MS-1", "MS-2", "MS-3"]
    assert all(p["photo"] for p in s.recommendations)
    assert not s.intent and not s.pending and not s.quick_offer_keys
    assert not (Session().recommendations)
    guard.pay.assert_not_called()


@pytest.mark.parametrize("unsafe", ["//bad.invalid/images/products/a.jpg", "../images/products/a.jpg",
                                      "/images/products/../a.jpg", "/uploads/products/a.svg",
                                      "/images/products/a.jpg?credential=secret", "data:image/png;base64,abc"])
def test_card_image_rejects_untrusted_urls(unsafe):
    assert ShoppingAgent._catalog_photo("store_main", [unsafe]) is None


def test_legacy_connector_photo_enrichment_only_matches_catalog_sku(monkeypatch):
    import httpx

    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    existing_client = httpx.AsyncClient
    called = []

    def respond(request):
        called.append(str(request.url))
        assert "cookie" not in request.headers and "authorization" not in request.headers
        return httpx.Response(200, json={"products": [
            {"id": 4, "images": ["images/products/known.jpg"]},
            {"id": 7, "images": ["//elsewhere.invalid/images/products/no.jpg"]},
            {"id": 9, "images": ["images/products/not-recommended.jpg"]},
        ]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: existing_client(transport=httpx.MockTransport(respond), **kw))
    agent, _ = shop(None)
    s = Session(trusted=["store_main"])
    s.products = {("store_main", f"MS-{sku}"): {"sku": f"MS-{sku}", "title_ka": f"Item {sku}"}
                  for sku in [4, 7]}
    asyncio.run(agent._set_recommendations(s, list(s.products)))
    assert called == ["http://127.0.0.1:8000/api/products"]
    assert [p["photo"] for p in s.recommendations] == ["http://127.0.0.1:8000/images/products/known.jpg", None]
