"""ჩვენი აგენტი ანრის ნამდვილ მაღაზიაში („ყველაფერი", my-store/): connector (merchants/my_store.py),
შეკვეთა და ბარათი მაღაზიის ბანკზე (payment_adapter/store_checkout.py), ანგარიშის დაკავშირება (ui/store_accounts.py).

მაღაზია იმავე პროცესში ეშვება თავისი ბაზით (tmp_path), ჩვენი სერვისები კი ისე, როგორც tests/test_agent.py-ში.
მაღაზიის მონაცემებს ჩვენი კოდი მხოლოდ მისი საჯარო API-ით ეხება.
"""
import asyncio
import dataclasses
import json
import sys
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

import firewall.api as firewall_api
import payment_adapter.api as adapter_api
from agent.clients import Guard, Merchants
from agent.loop import Session, ShoppingAgent
from common.redact import redact_cards
from firewall.api import MandateDocSource
from mandate.api import create_app as mandate_app
from mandate.ports import DecisionVerifier, HttpDecisionVerifier, McpQuoteSource
from mandate.service import MandateService
from merchants.my_store import build_my_store, category_of
from payment_adapter.store_checkout import split_street
from tests.test_agent import SVC_TOKEN, UI_TOKEN, FakeLLM
from ui import auth, payment_methods, store_accounts

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "my-store"))
from server.app import create_app as store_app  # pyright: ignore[reportMissingImports]  (ანრის მაღაზია, my-store/)
from server.config import load_settings  # pyright: ignore[reportMissingImports]

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")
STORE_PASSWORD = "store-pass-123"
ADMIN = {"identifier": "admin@shop.ge", "password": "admin-pass-123"}  # მაღაზიის ადმინი (მხოლოდ ტესტში)
GOOD_CARD = {"number": "4111111111111111", "expiry": "12/39", "cvc": "123", "holder": "NINO BERIDZE"}
DECLINED_CARD = {**GOOD_CARD, "number": "4000000000000002"}
THERMOS = {"natural_language_ka": "ტერმოსი მინდა, 50 ლარამდე", "category": "accessories", "query_ka": "ტერმოსი",
           "max_total_gel": 50, "max_items": 1, "recipient_ka": "ნინო ბერიძე", "phone": "599 12 34 56",
           "city": "თბილისი", "address_ka": "ვაჟა-ფშაველას გამზ. 12, ბინა 5", "payment_method": "card_prepaid"}


@pytest.fixture
def store(tmp_path):
    settings = dataclasses.replace(load_settings(), database_path=tmp_path / "store.sqlite3",
                                   uploads_dir=tmp_path / "uploads", public_url="http://testserver",
                                   admin_email=ADMIN["identifier"], admin_password=ADMIN["password"],
                                   payment_mode="mock")
    return store_app(settings)


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "agent_guard.db"))
    monkeypatch.delenv("AG_SECRET_KEY", raising=False)


def store_user(store, identifier="nino@shop.ge") -> TestClient:
    """მომხმარებელი, რომელიც მაღაზიაში თვითონ დარეგისტრირდა."""
    c = TestClient(store)
    r = c.post("/api/auth/register", json={"name": "ნინო", "identifier": identifier, "password": STORE_PASSWORD})
    assert r.status_code == 200, r.text
    return c


def build(store):
    """ჩვენი სერვისები + „ყველაფერი" (connector და adapter ერთსა და იმავე მაღაზიას მიმართავენ)."""
    servers = {"store_main": build_my_store(TestClient(store))}
    quotes = McpQuoteSource(servers)
    svc = MandateService("mandate-k1", b"k", quotes, decisions=cast(DecisionVerifier, None))
    mandate = TestClient(mandate_app(svc, ui_token=UI_TOKEN, service_token=SVC_TOKEN))
    fw = TestClient(firewall_api.create_app(source=MandateDocSource(mandate, quotes), keys=("fw-k1", b"fw"),
                                            audit=lambda e: None, ui_token=UI_TOKEN))
    svc.decisions = HttpDecisionVerifier(fw)
    adapter = adapter_api.create_app(mandate, fw, service_token=SVC_TOKEN, stores={"store_main": TestClient(store)},
                                     audit=lambda e: None, ui_token=UI_TOKEN)
    return Guard(mandate, fw, TestClient(adapter), ui_token=UI_TOKEN), Merchants(servers), adapter


def buy_script(s: Session, intent: dict = THERMOS) -> list:
    """propose → (დასტური) → ძებნა → quote → კალათა → გადახდა → (ბარათი) → გადახდა თავიდან → შეჯამება."""
    return [[("propose_intent", intent)],
            [("search_products", {"merchant_id": "store_main", "query_ka": "ტერმოსი"})],
            lambda r: [("create_quote", {"merchant_id": "store_main", "sku": r[0][0]["sku"], "quantity": 1})],
            lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
            lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})],
            lambda r: [("request_payment", {"cart_id": next(iter(s.carts))})],
            "ნაყიდია."]


def run(coro):
    return asyncio.run(coro)


def linked_session(store) -> tuple[Session, TestClient]:
    user = store_user(store)
    return Session(trusted=["store_main"], store_accounts={"store_main": user.cookies["store_session"]}), user


# ---------- connector ----------

def test_connector_maps_catalog_and_quotes_from_store(store):
    _, merchants, _ = build(store)
    found = run(merchants.call("store_main", "search_products", {"query_ka": "ტერმოსი"}))
    assert found[0]["sku"] == "MS-3" and found[0]["category"] == "accessories" and found[0]["price"]["amount_minor"] == 3500
    q = run(merchants.call("store_main", "create_quote", {"items": [{"sku": "MS-3", "quantity": 2}]}))
    store_q = TestClient(store).post("/api/cart/quote", json={"items": [{"product_id": 3, "quantity": 2}]}).json()
    assert q["total"]["amount_minor"] == store_q["total_minor"] and q["quote_hash"]
    assert run(merchants.call("store_main", "get_quote", {"quote_id": q["quote_id"]}))["quote_hash"] == q["quote_hash"]
    assert category_of("უცნობი") == "other"


@pytest.mark.parametrize("raw, street, house", [("ვაჟა-ფშაველას გამზ. 12, ბინა 5", "ვაჟა-ფშაველას გამზ.", "12, ბინა 5"),
                                                ("ჭავჭავაძის 3ა", "ჭავჭავაძის", "3ა"), ("საბურთალო", "საბურთალო", "-")])
def test_split_street(raw, street, house):
    assert split_street(raw) == (street, house)


# ---------- ყიდვა ----------

def test_card_purchase_is_ordered_and_paid_in_store(store):
    guard, merchants, adapter = build(store)
    s, user = linked_session(store)
    a = ShoppingAgent(guard, merchants, llm=FakeLLM(buy_script(s)))
    run(a.send(s, "ტერმოსი მინდა"))
    run(a.approve_intent(s, True))
    assert s.require_intent()["funding"]["mode"] == "merchant_checkout" and s.intent_status == "active"  # hold არ არის
    assert s.pending and s.pending["kind"] == "card" and s.payment is None
    run(a.provide_card(s, GOOD_CARD))
    assert s.payment and s.payment["status"] == "captured" and s.payment["card_last4"] == "1111"
    assert s.card is None and s.intent_status == "consumed"
    [order] = user.get("/api/orders").json()["orders"]  # შეკვეთა მომხმარებლის მაღაზიის ანგარიშზეა
    assert order["payment_status"] == "paid" and order["payment_method"] == "card"
    assert order["total_minor"] == s.payment["amount"]["amount_minor"] and s.payment["order_id"] == f"№{order['number']}"
    assert order["address"]["street"] == "ვაჟა-ფშაველას გამზ." and order["customer"]["phone"] == "+995599123456"
    # ბარათი არსად ჩანს: არც LLM-ის ისტორიაში, არც ჟურნალში, არც adapter-ის ჩანაწერში
    dump = json.dumps([s.messages, s.events, adapter.state.payments], default=str, ensure_ascii=False)
    assert "4111111111111111" not in dump and "store_session" not in dump
    assert s.store_accounts["store_main"] not in json.dumps([s.messages, s.events], default=str)


def test_linked_demo_card_pays_in_store(store):
    guard, merchants, _ = build(store)
    s, user = linked_session(store)
    account = auth.register("ნინო", "agent@nino.example.ge", "საიდუმლო-123")
    payment_methods.link_demo(account.id, "visa_approved")
    selected = payment_methods.default_for_user(account.id)
    assert selected is not None
    credentials = payment_methods.checkout_credentials(account.id, selected.profile_id)

    a = ShoppingAgent(guard, merchants, llm=FakeLLM(buy_script(s)))
    run(a.send(s, "ტერმოსი მინდა"))
    run(a.approve_intent(s, True))
    run(a.provide_card(s, credentials))

    assert s.payment and s.payment["status"] == "captured" and s.payment["card_last4"] == "6666"
    assert s.card is None and s.intent_status == "consumed"
    [order] = user.get("/api/orders").json()["orders"]
    assert order["payment_status"] == "paid"
    dump = json.dumps([s.messages, s.events], default=str, ensure_ascii=False)
    assert credentials["number"] not in dump and credentials["cvc"] not in dump


def test_declined_card_cancels_store_order(store):
    guard, merchants, _ = build(store)
    s, user = linked_session(store)
    a = ShoppingAgent(guard, merchants, llm=FakeLLM(buy_script(s)))
    run(a.send(s, "ტერმოსი"))
    run(a.approve_intent(s, True))
    run(a.provide_card(s, DECLINED_CARD))
    pay = [e for e in s.events if e["kind"] == "tool" and e["name"] == "request_payment"][-1]["output"]
    assert pay["status"] == "declined" and s.payment is None and s.intent_status == "active"  # სხვა ცდა შეიძლება
    [order] = user.get("/api/orders").json()["orders"]
    assert order["status"] == "cancelled" and order["payment_status"] == "failed"


def test_cash_on_delivery_orders_without_card(store):
    guard, merchants, _ = build(store)
    s, user = linked_session(store)
    script = buy_script(s, {**THERMOS, "payment_method": "cash_on_delivery"})
    del script[5]  # ბარათი არ სჭირდება: მეორე request_payment არ არის
    a = ShoppingAgent(guard, merchants, llm=FakeLLM(script))
    run(a.send(s, "ტერმოსი"))
    run(a.approve_intent(s, True))
    assert s.payment and s.payment["status"] == "pay_on_delivery"
    [order] = user.get("/api/orders").json()["orders"]
    assert order["payment_method"] == "cash" and order["status"] == "new"


def test_store_needs_linked_account(store):
    guard, merchants, _ = build(store)
    a = ShoppingAgent(guard, merchants, llm=FakeLLM([[("discover_stores", {})], "დააკავშირეთ ანგარიში."]))
    s = Session(trusted=["store_main"])
    assert a.allowed(s) == [] and a.needs_login(s) == ["store_main"]
    run(a.send(s, "ტერმოსი"))
    found = s.events[0]["output"]
    assert found["trusted"] == [] and found["needs_login"][0]["merchant_id"] == "store_main"


def test_card_number_typed_in_chat_is_redacted(store):
    guard, merchants, _ = build(store)
    a = ShoppingAgent(guard, merchants, llm=FakeLLM(["ბარათს მხოლოდ ფორმაში შეიყვანთ."]))
    s = Session()
    run(a.send(s, "აი ჩემი ბარათი 4111 1111 1111 1111 12/39"))
    assert "4111 1111" not in json.dumps(s.messages, ensure_ascii=False, default=str)
    assert redact_cards("ტელ 599123456, ბარათი 4000-0000-0000-0002") == ("ტელ 599123456, ბარათი •••• 0002", True)


# ---------- ანგარიშის დაკავშირება (UI-ის ბაზა) ----------

@pytest.fixture
def nino() -> auth.User:
    return auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")


def test_link_stores_only_encrypted_token(store, nino, monkeypatch, tmp_path):
    store_user(store)
    monkeypatch.setattr(store_accounts, "site_client", lambda mid: TestClient(store))
    with pytest.raises(store_accounts.StoreAccountError, match="არ მიიღო"):
        store_accounts.link(nino.id, "store_main", "nino@shop.ge", "wrong-password")
    linked = store_accounts.link(nino.id, "store_main", "nino@shop.ge", STORE_PASSWORD)
    assert linked.label == "ნინო · n***@shop.ge"
    token = store_accounts.tokens(nino.id)["store_main"]
    assert TestClient(store).get("/api/auth/me", headers={"Cookie": f"store_session={token}"}).json()["user"]["name"] == "ნინო"
    raw = (tmp_path / "agent_guard.db").read_bytes()
    assert token.encode() not in raw and STORE_PASSWORD.encode() not in raw
    assert store_accounts.unlink(nino.id, "store_main") and store_accounts.tokens(nino.id) == {}
    assert TestClient(store).get("/api/auth/me", headers={"Cookie": f"store_session={token}"}).json()["user"] is None


def test_account_page_only_manages_existing_links(store, nino, monkeypatch):
    store_user(store)
    monkeypatch.setattr(store_accounts, "site_client", lambda mid: TestClient(store))
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["user"] = nino
    at.run()
    at.switch_page("pages/account.py").run()
    assert not at.exception
    assert "slink_submit_store_main" not in {b.key for b in at.button}
    store_accounts.link(nino.id, "store_main", "nino@shop.ge", STORE_PASSWORD)
    at.run()
    at.button(key="sunlink_store_main").click().run()
    assert store_accounts.for_user(nino.id) == []


def test_validate_existing_store_login_and_unlink_without_logging_user_out(store, nino, monkeypatch):
    customer = store_user(store)
    token = customer.cookies["store_session"]
    monkeypatch.setattr(store_accounts, "site_client", lambda mid: TestClient(store))
    with pytest.raises(store_accounts.StoreAccountError):
        store_accounts.connect_browser_session(nino.id, "store_main", "example.invalid:8501", token)
    with pytest.raises(store_accounts.StoreAccountError):
        store_accounts.connect_browser_session(nino.id, "store_main", "127.0.0.1:8501", "invalid")
    assert store_accounts.for_user(nino.id) == []
    store_accounts.connect_browser_session(nino.id, "store_main", "127.0.0.1:8501", token)
    assert store_accounts.tokens(nino.id)["store_main"] == token
    assert store_accounts.unlink(nino.id, "store_main")
    assert customer.get("/api/auth/me").json()["user"] is not None


def test_browser_session_on_cloudflare_public_host(store, nino, monkeypatch):
    token = store_user(store).cookies["store_session"]
    monkeypatch.setattr(store_accounts, "site_client", lambda mid: TestClient(store))
    monkeypatch.setenv("PUBLIC_HOST", "agent-guard.example.workers.dev")
    with pytest.raises(store_accounts.StoreAccountError):
        store_accounts.connect_browser_session(nino.id, "store_main", "evil.example", token)
    store_accounts.connect_browser_session(nino.id, "store_main", "agent-guard.example.workers.dev", token)
    assert store_accounts.tokens(nino.id)["store_main"] == token


# ---------- თანხის დაბრუნება (მაღაზიის წესებით) ----------

def bought(store, extra: list):
    """ბარათით ნაყიდი ტერმოსი; extra: LLM-ის შემდეგი ნაბიჯები (დაბრუნება)."""
    guard, merchants, _ = build(store)
    s, user = linked_session(store)
    a = ShoppingAgent(guard, merchants, llm=FakeLLM(buy_script(s) + extra))
    run(a.send(s, "ტერმოსი"))
    run(a.approve_intent(s, True))
    run(a.provide_card(s, GOOD_CARD))
    assert s.payment and s.payment["status"] == "captured"
    return a, s, user


def refund_out(s: Session) -> dict:
    return [e for e in s.events if e.get("name") == "request_refund"][-1]["output"]


def admin(store) -> TestClient:
    c = TestClient(store)
    assert c.post("/api/auth/login", json=ADMIN).status_code == 200
    return c


def test_refund_before_shipping_cancels_order_and_returns_money(store):
    a, s, user = bought(store, [[("request_refund", {"reason_code": "changed_mind"})], "თანხა ბრუნდება."])
    run(a.send(s, "გადავიფიქრე, დამიბრუნეთ"))
    out, paid = refund_out(s), s.payment or {}
    assert out["status"] == "refunded" and out["refunded_total"]["amount_minor"] == paid["amount"]["amount_minor"]
    [order] = user.get("/api/orders").json()["orders"]
    assert order["status"] == "cancelled" and order["payment_status"] == "refunded"


def test_refund_after_delivery_is_request_store_admin_approves(store):
    a, s, user = bought(store, [[("request_refund", {"reason_code": "damaged"})], "მოთხოვნა გაიგზავნა."])
    [order] = user.get("/api/orders").json()["orders"]
    boss = admin(store)
    assert boss.patch(f"/api/admin/orders/{order['id']}", json={"status": "delivered"}).status_code == 200
    run(a.send(s, "დაზიანებული მოვიდა"))
    out = refund_out(s)
    assert out["status"] == "refund_requested" and out["refunded_total"]["amount_minor"] == 0
    [req] = user.get("/api/orders").json()["orders"][0]["refund_requests"]
    assert req["status"] == "requested" and req["reason"] == "ნივთი დაზიანებულია"
    assert boss.post(f"/api/admin/refunds/{req['id']}/approve", json={}).status_code == 200
    after = user.get("/api/orders").json()["orders"][0]
    # მაღაზიის წესი: მიღების შემდეგ ბრუნდება ნივთები, მიტანის საფასური არა
    assert after["payment_status"] == "partially_refunded"
    assert after["refunded_minor"] == after["total_minor"] - after["delivery_fee_minor"]


def test_refund_over_paid_is_blocked_by_firewall(store):
    a, s, user = bought(store, [[("request_refund", {"reason_code": "damaged", "amount_gel": 999})], "ვერ."])
    run(a.send(s, "დამიბრუნეთ 999"))
    assert "error" in refund_out(s)
    assert user.get("/api/orders").json()["orders"][0]["payment_status"] == "paid"


def test_customer_can_cancel_paid_order_before_dispatch(store):
    a, s, user = bought(store, [])
    payment_id = s.payment["payment_id"]
    unauthorized = a.guard.payment.post(f"/payments/{payment_id}/cancel-order",
                                        json={"account": s.store_accounts["store_main"]})
    assert unauthorized.status_code == 403
    assert user.get("/api/orders").json()["orders"][0]["status"] == "new"
    result = a.guard.cancel_store_order(payment_id, s.store_accounts["store_main"])
    assert result["status"] == "refunded"
    [order] = user.get("/api/orders").json()["orders"]
    assert order["status"] == "cancelled" and order["refunded_minor"] == order["total_minor"]


def test_cancel_does_not_turn_into_refund_after_delivery(store):
    a, s, user = bought(store, [])
    [order] = user.get("/api/orders").json()["orders"]
    boss = admin(store)
    assert boss.patch(f"/api/admin/orders/{order['id']}", json={"status": "delivered"}).status_code == 200
    from agent.clients import ToolError
    with pytest.raises(ToolError, match="CANCEL_NOT_ALLOWED"):
        a.guard.cancel_store_order(s.payment["payment_id"], s.store_accounts["store_main"])
    [after] = user.get("/api/orders").json()["orders"]
    assert after['status'] == "delivered" and after["refund_requests"] == []


def test_customer_can_cancel_unpaid_cash_order(store):
    guard, merchants, _ = build(store)
    s, user = linked_session(store)
    script = buy_script(s, {**THERMOS, "payment_method": "cash_on_delivery"})
    del script[5]
    a = ShoppingAgent(guard, merchants, llm=FakeLLM(script))
    run(a.send(s, "ტერმოსი"))
    run(a.approve_intent(s, True))
    result = guard.cancel_store_order(s.payment["payment_id"], s.store_accounts["store_main"])
    assert result["status"] == "cancelled"
    [order] = user.get("/api/orders").json()["orders"]
    assert order["status"] == "cancelled" and order["refunded_minor"] == 0
