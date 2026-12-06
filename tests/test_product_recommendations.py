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


def test_typed_browse_gets_photo_without_model_or_second_prompt(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    calls = []

    async def catalog(mid, op, args):
        calls.append((mid, op, args["query_ka"]))
        return [product("MS-4", "ჩანთა", ["images/products/tote-bag-1.jpg"]),
                product("MS-1", "კალამი", ["images/products/pen-1.jpg"])]

    agent, guard = shop(catalog)
    s = Session(trusted=["store_main"])
    assert "ნაპოვნი" in asyncio.run(agent.send(s, "მაჩვენე ჩანთა"))
    assert calls == [("store_main", "search_products", "ჩანთა")]
    assert [(p["sku"], p["photo"]) for p in s.recommendations] == [
        ("MS-4", "http://127.0.0.1:8000/images/products/tote-bag-1.jpg")]
    assert not s.pending and not s.intent and not s.quick_offer_keys
    guard.pay.assert_not_called()


def test_typed_thermos_followup_filters_budget_without_claiming_unknown_volume(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    calls = []
    wrong = product("MS-1", "თერმოსი 1 ლიტრი")
    unknown = product("MS-3", "ტერმოსი", ["images/products/thermos-1.jpg"])
    too_pricey = product("MS-6", "თერმოსი 0.5 ლ")
    too_pricey["price"]["amount_minor"] = 5100

    async def catalog(mid, op, args):
        calls.append((mid, op, args["max_price_minor"]))
        return [wrong, unknown, too_pricey]

    agent, guard = shop(catalog)
    s = Session(trusted=["store_main"])
    assert "მოცულობის" in asyncio.run(agent.send(s, "თერმოსის ყიდვა მინდა"))
    assert not calls
    reply = asyncio.run(agent.send(s, "0.5 ლიტრიანი მინდა, 50 ლარამდე."))
    assert "მოცულობა ვერ დავადასტურე" in reply and "მოცულობა მითითებული არ არის" in reply
    assert "25 ₾" in reply
    assert calls == [("store_main", "search_products", 5000)]
    assert [(p["sku"], p["photo"]) for p in s.recommendations] == [
        ("MS-3", "http://127.0.0.1:8000/images/products/thermos-1.jpg")]
    assert not s.pending and not s.intent and not s.quick_offer_keys
    guard.pay.assert_not_called()


def test_normal_get_product_only_turn_adds_verified_photo(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")

    async def catalog(mid, op, args):
        assert (mid, op, args) == ("store_main", "get_product", {"sku": "MS-4"})
        return product("MS-4", "ჩანთა", ["images/products/tote-bag-1.jpg"])

    agent, guard = shop(catalog, [[("get_product", {"merchant_id": "store_main", "sku": "MS-4"})],
                                  "ნაპოვნი ჩანთა 25 ლარი ღირს."])
    s = Session(trusted=["store_main"])
    assert "25 ლარი" in asyncio.run(agent.send(s, "რას იტყვი წიგნებისთვის თეთრ ჩანთაზე?"))
    assert s.recommendations[0]["photo"].endswith("/tote-bag-1.jpg")
    guard.pay.assert_not_called()


def test_no_matches_reply_suppresses_fuzzy_catalog_cards(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")

    async def catalog(mid, op, args):
        return [product("MS-8", "ზამთრის სამოსი", ["images/products/jacket.jpg"])]

    agent, _ = shop(catalog, [[("search_products", {"merchant_id": "store_main", "query_ka": "ზამთრის"})],
                              "სამწუხაროდ, თქვენი მოთხოვნის შესაბამისი ქუდი ვერ ვიპოვე."])
    s = Session(trusted=["store_main"])
    assert "ქუდი ვერ ვიპოვე" in asyncio.run(agent.send(s, "ზამთრის ქუდი მინდა"))
    assert not s.recommendations


@pytest.mark.parametrize(("reply", "expected"), [
    ("სამწუხაროდ, **მამაკაცის კლასიკური შარვალი ვერ ვიპოვე.**", True),
    ("სანდო მაღაზიებში ვერ ვნახე.", True),
    ("შესაბამისი პროდუქტი არ მოიძებნა.", True),
    ("ვიპოვე ჩანთა. ზუსტი ფასი ვერ ვიპოვე.", False),
    ("ვიპოვე თერმოსი, მაგრამ მოცულობა ვერ დავადასტურე.", False),
])
def test_detect_no_match_without_hiding_offers_with_missing_details(reply, expected):
    from agent.loop import reply_reports_no_matches

    assert reply_reports_no_matches(reply) is expected


def test_classic_trouser_browse_excludes_children_ski_and_thermal_but_includes_verified_mens_photo(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    reports = []
    rows = [
        product("MS-1", "ბავშვის სათხილამურო შარვალი"),
        {**product("MS-2", "თერმო საცვლის კომპლექტი"), "description_ka": "მამაკაცის შარვალი და მაისური"},
        product("MS-3", "მამაკაცის სპორტული შარვალი"),
    ]
    accepted = product("MS-4", "მამაკაცის კლასიკური შარვალი", ["images/products/trousers.jpg"])

    async def catalog(mid, op, args):
        reports.append((mid, op, args))
        return rows

    agent, guard = shop(catalog)
    s = Session(trusted=["store_main"])
    reply = asyncio.run(agent.send(s, "მამაკაცის კლასიკური შარვალი მინდა"))
    assert "შარვალი ვერ ვიპოვე" in reply and not s.recommendations
    assert reports == [("store_main", "search_products", {"query_ka": "მამაკაცის კლასიკური შარვალი", "size": None})]
    guard.inspect.assert_not_called()
    rows.append(accepted)
    reply = asyncio.run(agent.send(s, "ბიუჯეტი ჯერ არ დამიდგენია."))
    assert "ნაპოვნი ვარიანტები" in reply
    assert [(p["sku"], p["photo"]) for p in s.recommendations] == [
        ("MS-4", "http://127.0.0.1:8000/images/products/trousers.jpg")]
    rows.append(product("MS-5", "ჩანთა", ["images/products/bag.jpg"]))
    assert "ნაპოვნი ვარიანტები" in asyncio.run(agent.send(s, "მაჩვენე ჩანთა"))
    assert [p["sku"] for p in s.recommendations] == ["MS-5"]
    assert not s.pending and not s.intent
    guard.pay.assert_not_called()


def test_fallback_catalog_reads_start_concurrently_and_keep_merchant_order(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")

    async def run():
        gate = asyncio.Event()
        started = []

        async def catalog(mid, op, args):
            assert op == "search_products"
            if mid == "store_main":
                return []
            started.append(mid)
            if len(started) == 2:
                gate.set()
            await asyncio.wait_for(gate.wait(), timeout=0.5)
            return [product(mid, "ჩანთა")]

        llm = FakeLLM([[("search_products", {"merchant_id": "store_main", "query_ka": "ჩანთა"})],
                       "შესაბამისი ჩანთა ვიპოვე."])
        guard = Mock()
        guard.inspect.return_value = {"verdict": "clean"}
        agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main", "store_b", "store_a"], call=catalog), llm=llm)
        s = Session(trusted=["store_main", "store_b", "store_a"])
        await agent.send(s, "ჩანთის შერჩევაში დამეხმარე")
        assert [p["merchant_id"] for p in s.recommendations] == ["store_b", "store_a"]
        assert [e["merchant_id"] for e in s.events if e["kind"] == "catalog_fallback_checked"] == ["store_b", "store_a"]

    asyncio.run(run())
