"""ნამდვილი მაღაზია („ყველაფერი") ყიდვის შემდეგ: თანხის დაბრუნება აგენტიდან და შეკვეთის სტატუსი."""
import sqlite3

from agent.loop import ShoppingAgent
from tests.test_agent import FakeLLM
from tests.test_my_store import GOOD_CARD, THERMOS, build, buy_script, linked_session, run, store, tmp_db  # noqa: F401


def bought(store, intent=THERMOS):
    """თერმოსი ნაყიდია ბარათით (ან კურიერთან). აბრუნებს (agent, session, store-user, adapter)."""
    guard, merchants, adapter = build(store)
    s, user = linked_session(store)
    script = buy_script(s, intent)
    cash = intent.get("payment_method") == "cash_on_delivery"
    if cash:
        del script[5]
    a = ShoppingAgent(guard, merchants, llm=FakeLLM(script))
    run(a.send(s, "თერმოსი"))
    run(a.approve_intent(s, True))
    if not cash:
        run(a.provide_card(s, GOOD_CARD))
    assert s.payment and s.payment["status"] in ("captured", "pay_on_delivery")
    return a, s, user, adapter


def say(a, s, steps):
    a.llm = FakeLLM(steps)
    run(a.send(s, "..."))
    return [e for e in s.events if e["kind"] == "tool"][-1]["output"]


def set_order_status(store, status):
    """მაღაზიის ადმინი შეკვეთას „მიტანილად“ ნიშნავს (ტესტში პირდაპირ ბაზაში)."""
    with sqlite3.connect(str(store.state.settings.database_path)) as conn:
        conn.execute("UPDATE orders SET status = ?, delivered_at = CASE WHEN ? = 'delivered' THEN"
                     " strftime('%Y-%m-%dT%H:%M:%S+00:00','now') ELSE delivered_at END,"
                     " payment_status = CASE WHEN payment_method = 'cash' AND ? = 'delivered' THEN 'paid'"
                     " ELSE payment_status END", (status, status, status))


REFUND = [[("request_refund", {"reason_code": "changed_mind"})], "კარგი."]


# ---------- 1. თანხის დაბრუნება ----------

def test_refund_before_delivery_cancels_order_and_returns_money(store):
    a, s, user, _ = bought(store)
    out = say(a, s, REFUND)
    assert out["status"] == "refunded" and s.payment["status"] == "refunded"
    assert out["refunded_total"]["amount_minor"] == s.payment["amount"]["amount_minor"]
    [order] = user.get("/api/orders").json()["orders"]
    assert order["status"] == "cancelled" and order["payment_status"] == "refunded"
    assert s.store_accounts["store_main"] not in str(s.events)  # სესია LLM-ს და ჟურნალს არ ხვდება


def test_refund_after_delivery_sends_request_to_store(store):
    a, s, user, _ = bought(store)
    set_order_status(store, "delivered")
    out = say(a, s, [[("request_refund", {"reason_code": "size_mismatch"})], "გაიგზავნა."])
    assert out["status"] == "refund_requested" and s.payment["status"] == "captured"
    assert out["store_order"]["refund_request"]["status"] == "requested"
    [order] = user.get("/api/orders").json()["orders"]
    [req] = order["refund_requests"]
    assert req["status"] == "requested" and "ზომა არ მოერგო" in req["reason"]
    again = say(a, s, [[("request_refund", {"reason_code": "size_mismatch"})], "უკვე გაგზავნილია."])
    assert "error" in again and "უკვე გაგზავნილია" in again["error"]


def test_refund_while_delivering_is_refused(store):
    a, s, _, _ = bought(store)
    set_order_status(store, "delivering")
    out = say(a, s, REFUND)
    assert "error" in out and "გზაშია" in out["error"] and s.payment["status"] == "captured"


def test_partial_refund_is_explained(store):
    a, s, _, _ = bought(store)
    out = say(a, s, [[("request_refund", {"reason_code": "damaged", "amount_gel": 5})], "..."])
    assert "error" in out and "მთლიან შეკვეთაზე" in out["error"]


def test_cash_order_is_cancelled(store):
    a, s, user, _ = bought(store, {**THERMOS, "payment_method": "cash_on_delivery"})
    out = say(a, s, REFUND)
    assert out["status"] == "cancelled" and s.payment["status"] == "cancelled"
    [order] = user.get("/api/orders").json()["orders"]
    assert order["status"] == "cancelled"


# ---------- 3. შეკვეთის სტატუსი ----------

def store_admin(store):
    from fastapi.testclient import TestClient
    c = TestClient(store)
    c.post("/api/auth/register", json={"name": "ადმინი", "identifier": "boss@shop.ge", "password": "admin-pass-123"})
    with sqlite3.connect(str(store.state.settings.database_path)) as conn:
        conn.execute("UPDATE users SET role = 'admin' WHERE email = 'boss@shop.ge'")
    return c


STATUS = [[("check_order_status", {})], "აი სტატუსი."]


def test_order_status_follows_store(store):
    a, s, _, _ = bought(store)
    out = say(a, s, STATUS)
    assert out["store_order"]["status"] == "new" and out["store_order"]["status_ka"] == "მიღებულია, მუშავდება"
    set_order_status(store, "delivering")
    assert say(a, s, STATUS)["store_order"]["status_ka"] == "გზაშია"
    assert s.payment["store_order"]["status"] == "delivering"
    assert any(e["kind"] == "order_status" for e in s.events)


def test_store_approves_refund_and_agent_sees_money_back(store):
    a, s, _, _ = bought(store)
    set_order_status(store, "delivered")
    say(a, s, REFUND)
    admin = store_admin(store)
    [refund] = admin.get("/api/admin/refunds").json()["refunds"]
    assert admin.post(f"/api/admin/refunds/{refund['id']}/approve", json={"note": "დავაბრუნეთ"}).status_code == 200
    out = say(a, s, STATUS)
    # მიტანილ შეკვეთაზე მიტანის ფასი არ ბრუნდება (მაღაზიის წესი), ამიტომ „ნაწილობრივ“
    assert out["payment_status"] == "partially_refunded" and out["store_order"]["refund_request"]["status"] == "refunded"
    assert s.payment["refunded_total"]["amount_minor"] == 3500 == out["store_order"]["refunded_minor"]


def test_mock_store_status_is_payment_only(store):
    a, s, _, _ = bought(store)
    s.payment["provider"]["merchant_id"] = "store_a"  # სადემო მაღაზიის შეკვეთა
    out = say(a, s, STATUS)
    assert "სადემო" in out["note"]


# ---------- 4. მიტანის ვადა ----------

def test_delivery_days_come_from_store_admin(store):
    from datetime import datetime, timedelta
    from tests.test_my_store import build as build_all
    _, merchants, _ = build_all(store)
    p = run(merchants.call("store_main", "get_product", {"sku": "MS-3"}))
    assert p["delivery_days"] == 2  # ნაგულისხმევი
    admin = store_admin(store)
    r = admin.put("/api/admin/settings", json={"delivery_fee": 5, "subscription_price": 9.99, "delivery_days": 5})
    assert r.status_code == 200 and r.json()["settings"]["delivery_days"] == 5
    assert run(merchants.call("store_main", "get_product", {"sku": "MS-3"}))["delivery_days"] == 5
    q = run(merchants.call("store_main", "create_quote", {"items": [{"sku": "MS-3", "quantity": 1}]}))
    eta = datetime.fromisoformat(q["delivery_eta"].replace("Z", "+00:00"))
    assert (eta.date() - datetime.now(eta.tzinfo).date()) == timedelta(days=5)
    assert admin.put("/api/admin/settings", json={"delivery_fee": 5, "subscription_price": 9.99,
                                                  "delivery_days": -1}).status_code == 422


# ---------- 5. ⭐ გამოწერა ----------

def test_agent_explains_membership_but_cannot_subscribe(store):
    from tests.test_my_store import build as build_all
    guard, merchants, _ = build_all(store)
    s, _ = linked_session(store)
    a = ShoppingAgent(guard, merchants, llm=FakeLLM([[("store_membership_info", {"merchant_id": "store_main"})], "..."]))
    run(a.send(s, "გამოწერა ღირს?"))
    info = [e for e in s.events if e["kind"] == "tool"][-1]["output"]
    assert info["price"]["amount_minor"] == 999 and not info["is_member"] and "ვერ აფორმებს" in info["note"]
    assert "subscribe_url" not in info and "subscribe" not in {t["name"] for t in a.tools}
    assert s.store_accounts["store_main"] not in str(s.messages)


def test_membership_savings_on_quote(store):
    a, s, _, _ = bought(store)
    qid = next(iter(s.quotes))
    out = say(a, s, [[("store_membership_info", {"merchant_id": "store_main", "quote_id": qid})], "..."])
    assert out["savings_on_items"]["amount_minor"] == 500  # მიტანა გამომწერს უფასოა


def test_user_subscribes_from_account_page(store, monkeypatch):
    import re
    from fastapi.testclient import TestClient
    from tests.test_my_store import GOOD_CARD as CARD, store_user
    from ui import auth, store_accounts
    store_user(store)
    monkeypatch.setattr(store_accounts, "site_client", lambda mid: TestClient(store))
    nino = auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")
    store_accounts.link(nino.id, "store_main", "nino@shop.ge", "store-pass-123")
    assert store_accounts.membership(nino.id, "store_main")["can_subscribe"]
    url = store_accounts.start_membership(nino.id, "store_main")
    path = re.sub(r"^https?://[^/]+", "", url)
    pay = TestClient(store).post(path, data={"action": "approve", "card_number": CARD["number"],
                                             "card_expiry": CARD["expiry"], "card_cvc": CARD["cvc"]},
                                 follow_redirects=False)
    assert pay.status_code == 303
    sub = store_accounts.membership(nino.id, "store_main")
    assert sub["is_member"] and sub["auto_renew"]
    assert not store_accounts.cancel_membership(nino.id, "store_main")["auto_renew"]


def test_account_page_shows_subscribe_button(store, monkeypatch):
    from fastapi.testclient import TestClient
    from streamlit.testing.v1 import AppTest
    from tests.test_my_store import APP, store_user
    from ui import auth, store_accounts
    store_user(store)
    monkeypatch.setattr(store_accounts, "site_client", lambda mid: TestClient(store))
    nino = auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")
    store_accounts.link(nino.id, "store_main", "nino@shop.ge", "store-pass-123")
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["user"] = nino
    at.run()
    at.switch_page("pages/account.py").run()
    assert not at.exception
    at.button(key="subscribe_store_main").click().run()
    assert not at.exception and at.session_state["suburl_store_main"].startswith("http://testserver/api/payments/mock/")
