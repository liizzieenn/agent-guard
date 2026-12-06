"""„ჩქარა“ და Crypto Shop აგენტის ხელსაწყოებით: ძებნა LLM-ით, შეკვეთა მხოლოდ UI-ის დასტურით."""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

from agent import service_shops, service_tools
from agent.loop import Session, ShoppingAgent

ITEM = {"venue_id": 9, "venue": "დილის ფინჯანი", "emoji": "☕", "item_id": 39, "name": "კაპუჩინო",
        "price_minor": 700, "min_order_minor": 500, "delivery_percent": 15}


def agent():
    return ShoppingAgent(Mock(), SimpleNamespace(ids=["store_main"]), llm=Mock(), checkout_forms=True)


def test_agent_has_service_tools_and_messages_reach_the_model():
    a = agent()
    names = {t["name"] for t in a.tools}
    assert {"chqara_menu", "crypto_prices", "request_service_order"} <= names
    # the old keyword shortcut answered food/crypto messages without the model
    import inspect
    assert "catalog_for" not in inspect.getsource(ShoppingAgent.send)


def test_menu_and_order_request_use_store_data_not_model_data(monkeypatch):
    monkeypatch.setattr(service_shops, "chqara_offers", lambda text, limit=6: [ITEM])
    monkeypatch.setattr(service_shops, "chqara_item", lambda v, i: ITEM)
    s = Session(messages=[{"role": "user", "content": "კაპუჩინო"}])
    early = asyncio.run(service_tools.run(s, "request_service_order", {"shop": "chqara", "venue_id": 9, "item_id": 39}))
    assert "error" in early and s.pending is None
    s.messages.append({"role": "user", "content": "კი, შემიკვეთე"})
    out = asyncio.run(service_tools.run(s, "chqara_menu", {"query_ka": "კაპუჩინო"}))
    assert out["offers"][0]["price_gel"] == 7.0 and out["delivery_percent"] == 15
    out = asyncio.run(service_tools.run(s, "request_service_order",
                                        {"shop": "chqara", "venue_id": 9, "item_id": 39, "quantity": 2}))
    assert out["status"] == "pending_user"
    assert s.pending["kind"] == "service_order" and s.pending["offer"]["price_minor"] == 700
    assert s.pending["quantity"] == 2
    # second order while one waits is refused
    assert "error" in asyncio.run(service_tools.run(s, "request_service_order", {"shop": "chqara", "venue_id": 9, "item_id": 39}))
    assert service_tools.finish(s, "✅ F-1") == "✅ F-1" and s.pending is None


def test_cancel_and_crypto(monkeypatch):
    monkeypatch.setattr(service_shops, "crypto_coin", lambda sym: ({"symbol": "SOL", "name": "Solana", "gel": 150.0},
                                                                    {"min_gel": 5, "max_gel": 5000}))
    s = Session(messages=[{"role": "user", "content": "SOL"}, {"role": "user", "content": "კი"}])
    asyncio.run(service_tools.run(s, "request_service_order", {"shop": "crypto", "symbol": "sol", "gel": 30}))
    assert s.pending["shop"] == "crypto" and s.pending["gel"] == 30
    assert "არ ვაფორმებ" in service_tools.finish(s, None) and s.pending is None


def test_store_errors_reach_the_model_as_text(monkeypatch):
    def closed(v, i):
        raise service_shops.ServiceShopError("„X“ ახლა დაკეტილია.")
    monkeypatch.setattr(service_shops, "chqara_item", closed)
    s = Session(messages=[{"role": "user", "content": "x"}, {"role": "user", "content": "კი"}])
    out = asyncio.run(service_tools.run(s, "request_service_order", {"shop": "chqara", "venue_id": 1, "item_id": 2}))
    assert out == {"error": "„X“ ახლა დაკეტილია."} and s.pending is None


def test_delivery_eta_comes_from_store_only_when_district_is_given(monkeypatch):
    import httpx

    seen = []

    def respond(request):
        seen.append((request.method, request.url.path, request.url.params.get("district")))
        assert "cookie" not in request.headers and "authorization" not in request.headers
        if request.url.path == "/api/venues":
            eta = {"eta_minutes": 27} if request.url.params.get("district") else {}
            return httpx.Response(200, json={"venues": [
                {"id": 9, "name": "კაფე", "kind": "cafe", "is_open": True,
                 "delivery_percent": 15, "min_order_minor": 800, **eta},
                {"id": 10, "name": "დაკეტილია", "kind": "cafe", "is_open": False},
            ]})
        assert request.url.path == "/api/venues/9"
        return httpx.Response(200, json={"menu": [
            {"id": 39, "name": "კაპუჩინო", "price_minor": 700, "is_available": True},
            {"id": 40, "name": "ლატე", "price_minor": 800, "is_available": False},
        ]})

    monkeypatch.setattr(service_shops, "_client", lambda: httpx.Client(transport=httpx.MockTransport(respond)))
    s = Session()
    plain = asyncio.run(service_tools.run(s, "chqara_menu", {"query_ka": "კაპუჩინო"}))
    eta = asyncio.run(service_tools.run(s, "chqara_menu", {"query_ka": "კაპუჩინო", "district_ka": "ვაკე"}))
    assert plain["offers"][0]["estimated_minutes"] is None
    assert eta["offers"][0]["estimated_minutes"] == 27
    assert eta["offers"][0]["min_order_gel"] == 8
    assert eta["delivery_percent"] == 15
    assert ("GET", "/api/venues", "ვაკე") in seen
    assert s.pending is None


def test_crypto_unknown_symbol_is_not_replaced_with_other_assets(monkeypatch):
    import httpx

    requests = []

    def respond(request):
        requests.append(request.url.path)
        assert request.method == "GET"
        return httpx.Response(200, json={
            "coins": [{"symbol": "SOL", "name": "Solana", "gel": 150}],
            "live": False, "fee_percent": 1.5, "min_gel": 5, "max_gel": 5000,
        })

    monkeypatch.setattr(service_shops, "_client", lambda: httpx.Client(transport=httpx.MockTransport(respond)))
    s = Session()
    unknown = asyncio.run(service_tools.run(s, "crypto_prices", {"query_ka": "NOTACOIN"}))
    assert unknown["no_match"] and unknown["coins"] == [] and requests == []
    found = asyncio.run(service_tools.run(s, "crypto_prices", {"query_ka": "სოლანა"}))
    assert found["coins"][0]["symbol"] == "SOL"
    assert found["live"] is False and found["price_is_quote"] is False
    assert "მხოლოდ" in found["devnet_checkout"] and found["fee_percent"] == 1.5
    assert requests == ["/api/prices"] and s.pending is None


def test_agent_send_routes_follow_up_and_retains_prior_menu_context(monkeypatch):
    import json

    from tests.test_agent import FakeLLM

    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    calls = []

    def menu(text, limit, *, district=None):
        calls.append((text, district))
        return [{**ITEM, "eta_minutes": 25 if district else None}]

    monkeypatch.setattr(service_shops, "chqara_offers", menu)

    class CheckedModel(FakeLLM):
        def __call__(self, system, messages, tools):
            assert "საცალო ნივთების კატალოგი მხოლოდ" in system
            assert "ეს არ ზღუდავს „ჩქარას“ მენიუსა და Crypto Shop-ის ფასების" in system
            if len(self.script) == 2:
                assert any(m.get("content") == "კაპუჩინო რამდენ ხანში მოვა?" for m in messages)
                assert messages[-1]["content"] == "ვაკე"
            if len(self.script) == 1:
                result = json.loads(messages[-1]["content"][0]["content"])
                assert result["offers"][0]["estimated_minutes"] == 25
            return super().__call__(system, messages, tools)

    llm = CheckedModel([[("chqara_menu", {"query_ka": "კაპუჩინო"})],
                        "კაპუჩინო ₾7 ღირს. რომელ უბანში გინდა მიტანა?",
                        [("chqara_menu", {"query_ka": "კაპუჩინო", "district_ka": "ვაკე"})],
                        "ვაკეში დაახლოებით 25 წუთი."])
    guard = Mock()
    a = ShoppingAgent(guard, SimpleNamespace(ids=["store_main"]), llm=llm, checkout_forms=True)
    s = Session()
    assert "რომელ უბანში" in asyncio.run(a.send(s, "კაპუჩინო რამდენ ხანში მოვა?"))
    assert "25 წუთი" in asyncio.run(a.send(s, "ვაკე"))
    assert calls == [("კაპუჩინო", None), ("კაპუჩინო", "ვაკე")]
    assert s.pending is None
    guard.pay.assert_not_called()
