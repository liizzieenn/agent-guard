import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import httpx

from agent import service_catalogs
from agent.loop import Session, ShoppingAgent


def test_route_catalogs_without_interfering_with_retail_payments_or_schedules():
    route = service_catalogs.catalog_for
    assert route("მაჩვენე ერთი კაპუჩინო და კრუასანი") == "delivery"
    assert route("Delivery-ში პიცა მომიძებნე") == "delivery"
    assert route("ყავის აპარატის ყიდვა მინდა") is None
    assert route("ყოველ დილით 9-ზე ყავა შემიკვეთე") is None
    assert route("სოლანათი მიყიდე თერმოსი") is None
    assert route("Solana-თი გადახდა") is None
    assert route("Crypto Shop-ში ETH და SOL ფასები მაჩვენე") == "crypto"
    assert route("მაჩვენე ბიტკოინის ფასი") == "crypto"
    assert route("Delivery და Crypto Shop") == "both"


def test_connector_uses_only_read_only_endpoints_and_never_calls_model(monkeypatch):
    seen = []

    def route(request):
        seen.append((request.method, request.url.host, request.url.path))
        assert request.method == "GET"
        assert request.url.host == "127.0.0.1"
        assert not request.url.query
        assert not request.headers.get("cookie")
        assert not request.headers.get("authorization")
        match request.url.path:
            case "/api/venues":
                return httpx.Response(200, json={"venues": [{"id": 8, "name": "დილის ფინჯანი", "is_open": True}]})
            case "/api/venues/8":
                return httpx.Response(200, json={"menu": [
                    {"name": "კაპუჩინო", "section": "ყავა", "price_minor": 700, "is_available": True},
                    {"name": "კრუასანი", "section": "დესერტი", "price_minor": 500, "is_available": True},
                    {"name": "კაპუჩინო XL", "price_minor": 900, "is_available": False}
                ]})
            case "/api/prices":
                return httpx.Response(200, json={"live": False, "coins": [
                    {"name": "Bitcoin", "symbol": "BTC", "gel": 100000},
                    {"name": "Solana", "symbol": "SOL", "gel": 151.46}
                ]})
        raise AssertionError(request.url)

    client = httpx.AsyncClient
    monkeypatch.setattr(service_catalogs.httpx, "AsyncClient",
                        lambda **kwargs: client(transport=httpx.MockTransport(route), **kwargs))
    guard, model = Mock(), Mock()
    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main"]), llm=model, checkout_forms=True)
    session = Session(recommendations=[{"sku": "MS-1"}], selected_offer=("store_main", "MS-1"))
    reply = asyncio.run(agent.send(session, "კაპუჩინო და კრუასანი მინდა"))
    assert "7.00 ₾" in reply and "5.00 ₾" in reply and "XL" not in reply
    assert "მიტანა (15%) ემატება" in reply and "„შეკვეთას“" in reply
    assert session.recommendations == [] and session.selected_offer is None
    reply = asyncio.run(agent.send(session, "მაჩვენე Solana-ს ფასი Crypto Shop-ში"))
    assert "SOL" in reply and "151.46 ₾" in reply and "BTC" not in reply
    assert "არა მიმდინარე საბაზრო კურსი" in reply
    assert reply.startswith("**Crypto Shop**") and "„ყიდვას“" in reply
    assert {path for _, _, path in seen} == {"/api/venues", "/api/venues/8", "/api/prices"}
    assert session.pending is None
    guard.pay.assert_not_called()
    guard.propose_intent.assert_not_called()
    model.assert_not_called()


def test_untrusted_base_is_not_queried(monkeypatch):
    monkeypatch.setenv("DELIVERY_CATALOG_URL", "https://example.com")
    assert "delivery" not in service_catalogs.sources()
    assert "მისამართი მიუწვდომელია" in asyncio.run(service_catalogs.lookup("delivery", "ყავა"))
