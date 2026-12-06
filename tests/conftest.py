import copy
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from common.auth import bearer, human_headers
from common.crypto import sha256_hash
from mandate.api import create_app
from mandate.models import VerifiedDecision
from mandate.ports import Unavailable
from mandate.service import MandateService


@pytest.fixture(autouse=True)
def _no_local_solana(monkeypatch, tmp_path):
    """ტესტები არ უნდა დაეყრდნოს დეველოპერის .env-ს ან .solana/keys-ს (PAYMENT_MODE=solana ლოკალურად)."""
    monkeypatch.setenv("SOLANA_KEYS_DIR", str(tmp_path / "solana-keys"))
    for name in ("PAYMENT_MODE", "AUDIT_ANCHOR", "SOLANA_RPC_URL", "SOLANA_WALLET_STORE_A", "SOLANA_WALLET_STORE_B",
                 "SOLANA_WALLET_STORE_C", "SOLANA_WALLET_PAYER", "SOLANA_WALLET_OPERATOR",
                 # Solana Devnet „ყველაფრის“ checkout-ში (ლოკალური დემო .env-ში ჩართავს)
                 "STORE_SOLANA_CHECKOUT", "STORE_SOLANA_PRIMARY", "SOLANA_WALLET_STORE_MAIN",
                 "SOLANA_DEMO_PAYER_WALLET"):
        monkeypatch.delenv(name, raising=False)

T0 = datetime(2026, 12, 5, 12, 0, 0, tzinfo=timezone.utc)
KEY = b"test-key"
UI_TOKEN, SERVICE_TOKEN = "ui-test", "svc-test"
UI = human_headers(UI_TOKEN)
SVC = bearer(SERVICE_TOKEN)


class FakeClock:
    def __init__(self, t: datetime = T0):
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kw) -> None:
        self.t += timedelta(**kw)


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
    "ship_to": {"recipient_ka": "ნინო ბერიძე", "phone": "599 12 34 56", "city": "თბილისი",
                "address_ka": "ვაჟა-ფშაველას გამზ. 12, ბინა 5"},
    "hitl_policy": {"over_budget_ask_up_to_pct": 20, "late_delivery": "ask_human"},
}

# v0.2-ის დემოს მთავარი შემთხვევა: B-JKT-128-NAVY, 255 + 10 = 265₾
QUOTE = {
    "quote_id": "q_b_7781",
    "merchant_id": "store_b",
    "items": [{"sku": "B-JKT-128-NAVY", "title_ka": "ბავშვის ზამთრის ქურთუკი, მუქი ლურჯი",
               "category": "kids_outerwear", "quantity": 1, "size": "128",
               "unit_price": {"amount_minor": 25500, "currency": "GEL"},
               "payee_account": "MRC-B-0002"}],
    "shipping": {"amount": {"amount_minor": 1000, "currency": "GEL"}, "city": "თბილისი"},
    "total": {"amount_minor": 26500, "currency": "GEL"},
    "delivery_eta": "2026-12-09T20:00:00Z",
    "expires_at": "2026-12-05T12:20:00Z",
}


def with_hash(q: dict) -> dict:
    q = {k: v for k, v in q.items() if k != "quote_hash"}
    return {**q, "quote_hash": sha256_hash(q)}


class FakeQuotes:
    """მაღაზიის get_quote. quotes[(merchant_id, quote_id)] = quote."""

    def __init__(self):
        self.quotes: dict[tuple[str, str], dict] = {}
        self.down = False

    def add(self, **overrides) -> dict:
        q = with_hash({**copy.deepcopy(QUOTE), **overrides})
        self.quotes[(q["merchant_id"], q["quote_id"])] = q
        return q

    def get_quote(self, merchant_id: str, quote_id: str) -> dict | None:
        if self.down:
            raise Unavailable("down")
        q = self.quotes.get((merchant_id, quote_id))
        return copy.deepcopy(q) if q else None


class FakeDecisions:
    """Firewall-ის /verify. decisions[id] = VerifiedDecision."""

    def __init__(self, clock: FakeClock):
        self.clock, self.decisions, self.down, self.n = clock, {}, False, 0

    def issue(self, cart: dict, verdict: str = "allow", human_approval_id: str | None = None,
              ttl_min: int = 10, **subject_overrides) -> str:
        self.n += 1
        did = f"fd_test{self.n}"
        subject = {"action": "pay", "intent_id": cart["intent_id"], "cart_id": cart["id"],
                   "cart_hash": sha256_hash(cart), "merchant_id": cart["merchant"]["id"], "amount": cart["total"],
                   **subject_overrides}
        self.decisions[did] = VerifiedDecision.model_validate({
            "decision_id": did, "valid": True, "verdict": verdict, "subject": subject,
            "expires_at": self.clock() + timedelta(minutes=ttl_min), "human_approval_id": human_approval_id})
        return did

    def verify(self, decision_id: str) -> VerifiedDecision:
        if self.down:
            raise Unavailable("down")
        return self.decisions.get(decision_id) or VerifiedDecision(decision_id=decision_id, valid=False)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def quotes() -> FakeQuotes:
    q = FakeQuotes()
    q.add()
    return q


@pytest.fixture
def decisions(clock) -> FakeDecisions:
    return FakeDecisions(clock)


@pytest.fixture
def svc(clock, quotes, decisions) -> MandateService:
    return MandateService("mandate-k1", KEY, quotes, decisions, preauth_mode="intent", clock=clock)


@pytest.fixture
def client(svc) -> TestClient:
    return TestClient(create_app(svc, ui_token=UI_TOKEN, service_token=SERVICE_TOKEN))
