"""„ჩქარა“ / Crypto Shop: შეთავაზების ბარათები ღილაკებით და შეკვეთის ფანჯარა (მაღაზიის API mock-ით)."""
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from agent import service_shops
from ui import addresses, devnet_wallets, state

SCRIPT = '''
import streamlit as st
from ui.components.service_shop import service_order_card

class Agent:
    async def finish_service_order(self, s, summary):
        st.session_state["finished"] = summary
        return summary or "გაუქმდა"

st.session_state.setdefault("chat", [])
service_order_card(Agent(), PENDING)
'''

OFFER = {"venue_id": 8, "venue": "დილის ფინჯანი", "emoji": "☕", "item_id": 3, "name": "კაპუჩინო",
         "price_minor": 700, "min_order_minor": 0}
COIN = {"symbol": "SOL", "name": "Solana", "gel": 150.0, "decimals": 9}


def common(monkeypatch):
    monkeypatch.setattr(state, "require_user", lambda: SimpleNamespace(id="u1", name="ნინო"))
    monkeypatch.setattr(state, "act", lambda fn, *a, user_text=None: state.st.session_state.__setitem__("acted", a))
    monkeypatch.setattr(addresses, "for_user", lambda uid: [])
    monkeypatch.setattr(devnet_wallets, "address_for_user", lambda uid: None)


def app(pending):
    at = AppTest.from_string(SCRIPT.replace("PENDING", repr(pending)), default_timeout=10).run()
    assert not at.exception
    return at


def test_chqara_card_asks_to_sign_in_first(monkeypatch):
    common(monkeypatch)
    monkeypatch.setattr(service_shops, "chqara_account", lambda token: None)
    at = app({"kind": "service_order", "shop": "chqara", "offer": OFFER, "quantity": 2})
    assert any("შედით „ჩქარაში“" in info.value for info in at.info)


def test_crypto_card_has_card_form_and_cancel(monkeypatch):
    common(monkeypatch)
    at = app({"kind": "service_order", "shop": "crypto", "coin": COIN, "limits": {"min_gel": 5, "max_gel": 5000}, "gel": 30})
    assert any(t.label == "ბარათის ნომერი" for t in at.text_input)
    assert at.number_input[0].value == 30
    at.button(key="service_order_cancel").click().run()
    assert at.session_state["acted"] == (None,)


def test_signed_in_chqara_order_needs_confirm(monkeypatch):
    common(monkeypatch)
    placed = []
    monkeypatch.setattr(service_shops, "chqara_account", lambda token: {"name": "ნინო", "phone": "599123456"})
    monkeypatch.setattr(service_shops, "chqara_districts", lambda: ["ვაკე"])
    monkeypatch.setattr(service_shops, "chqara_quote", lambda *a: {
        "subtotal_minor": 1400, "delivery_percent": 15, "delivery_fee_minor": 210, "total_minor": 1610,
        "eta_minutes": 25, "min_order_ok": True, "venue": {"min_order_minor": 0}})
    monkeypatch.setattr(service_shops, "chqara_order", lambda token, order: placed.append(order) or {
        "number": "F-ABC123", "payment_status": "cash_on_delivery", "total_minor": 1610,
        "delivery_fee_minor": 210, "eta_minutes": 25, "venue": {"name": "დილის ფინჯანი"}})
    at = app({"kind": "service_order", "shop": "chqara", "offer": OFFER, "quantity": 2})
    assert at.number_input[0].value == 2 and not placed
    {t.label: t for t in at.text_input}["ქუჩა"].input("ჭავჭავაძე").run()
    {t.label: t for t in at.text_input}["სახლის ნომერი"].input("12").run()
    next(b for b in at.button if b.label.startswith("ვადასტურებ")).click().run()
    assert not at.exception
    assert placed and placed[0]["payment_method"] == "cash" and placed[0]["items"][0]["quantity"] == 2
    assert "F-ABC123" in at.session_state["acted"][0]


def test_reply_kind():
    assert service_shops.reply_kind("**ჩქარა · Delivery**\n\n- x") == "chqara"
    assert service_shops.reply_kind("ჩვეულებრივი პასუხი") is None


def test_store_links_use_public_url_on_cloudflare(monkeypatch):
    from common.merchants import public_site_url
    from ui.store_accounts import merchant_login_url
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("STORE_PUBLIC_URL", "https://ag.example.workers.dev/yvelaferi")
    assert merchant_login_url("store_main") == "https://ag.example.workers.dev/yvelaferi/account.html"
    monkeypatch.delenv("STORE_PUBLIC_URL")
    assert public_site_url("store_main") == "http://127.0.0.1:8000"
