"""„ჩქარა“ და Crypto Shop აგენტის ხელსაწყოებით: ძებნა LLM-ით, შეკვეთა მხოლოდ UI-ის დასტურით."""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

from agent import service_shops, service_tools
from agent.loop import Session, ShoppingAgent

ITEM = {"venue_id": 9, "venue": "დილის ფინჯანი", "emoji": "☕", "item_id": 39, "name": "კაპუჩინო",
        "price_minor": 700, "min_order_minor": 500}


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
