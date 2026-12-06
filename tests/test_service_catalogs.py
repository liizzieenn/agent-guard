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


def test_untrusted_base_is_not_queried(monkeypatch):
    monkeypatch.setenv("DELIVERY_CATALOG_URL", "https://example.com")
    assert "delivery" not in service_catalogs.sources()
    assert "მისამართი მიუწვდომელია" in asyncio.run(service_catalogs.lookup("delivery", "ყავა"))
