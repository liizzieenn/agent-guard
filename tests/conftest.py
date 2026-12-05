import copy
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from mandate.api import create_app
from mandate.service import MandateService

T0 = datetime(2026, 12, 5, 12, 0, 0, tzinfo=timezone.utc)
KEY = b"test-key"


class FakeClock:
    def __init__(self, t: datetime = T0):
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kw) -> None:
        self.t += timedelta(**kw)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def svc(clock) -> MandateService:
    return MandateService("mandate-k1", KEY, clock=clock)


@pytest.fixture
def client(svc) -> TestClient:
    return TestClient(create_app(svc))


INTENT_REQ = {
    "natural_language_ka": "შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე, პარასკევამდე უნდა მოვიდეს",
    "constraints": {
        "categories": ["kids_outerwear"],
        "item_hints": {"query_ka": "ზამთრის ქურთუკი", "size": "128"},
        "max_total": {"amount_minor": 25000, "currency": "GEL"},
        "max_items": 1,
        "allowed_merchants": ["store_a", "store_b"],
        "deliver_by": "2026-12-11T20:00:00Z",
    },
    "hitl_policy": {"over_budget_ask_up_to_pct": 20, "late_delivery": "ask_human"},
}

QUOTE = {
    "quote_id": "q_b_7781",
    "merchant_id": "store_b",
    "items": [{"sku": "B-JKT-128-NAVY", "quantity": 1, "size": "128",
               "unit_price": {"amount_minor": 23900, "currency": "GEL"}}],
    "shipping": {"amount": {"amount_minor": 1000, "currency": "GEL"}, "city": "თბილისი"},
    "total": {"amount_minor": 24900, "currency": "GEL"},
    "delivery_eta": "2026-12-09",
    "expires_at": "2026-12-05T12:20:00Z",
    "quote_hash": "sha256:9a0e",
}

PRODUCTS = [{"sku": "B-JKT-128-NAVY", "title_ka": "ბავშვის ზამთრის ქურთუკი, მუქი ლურჯი", "category": "kids_outerwear"}]


def cart_req(intent_id: str, **quote_overrides) -> dict:
    q = copy.deepcopy(QUOTE)
    q.update(quote_overrides)
    return {"intent_id": intent_id, "merchant": {"id": q["merchant_id"], "name_ka": "ზამთრის ბაზა"},
            "quote": q, "products": copy.deepcopy(PRODUCTS)}


def priced(unit_minor: int, qty: int = 1, ship: int = 1000) -> dict:
    """quote-ის ველები სხვა ფასით/რაოდენობით (ჯამი თანმიმდევრულია)."""
    return {
        "items": [{"sku": "B-JKT-128-NAVY", "quantity": qty, "size": "128",
                   "unit_price": {"amount_minor": unit_minor, "currency": "GEL"}}],
        "shipping": {"amount": {"amount_minor": ship, "currency": "GEL"}, "city": "თბილისი"},
        "total": {"amount_minor": unit_minor * qty + ship, "currency": "GEL"},
    }
