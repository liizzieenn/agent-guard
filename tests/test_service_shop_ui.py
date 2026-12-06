"""„ჩქარა“ / Crypto Shop: შეთავაზების ბარათები ღილაკებით და შეკვეთის ფანჯარა (მაღაზიის API mock-ით)."""
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from ui import addresses, devnet_wallets, service_shops, state

SCRIPT = '''
import streamlit as st
from ui.components.service_shop import service_offers
st.session_state.setdefault("chat", [])
service_offers(KIND, "კაპუჩინო", 2)
'''

OFFER = {"venue_id": 8, "venue": "დილის ფინჯანი", "emoji": "☕", "item_id": 3, "name": "კაპუჩინო",
         "price_minor": 700, "min_order_minor": 0}
COIN = {"symbol": "SOL", "name": "Solana", "gel": 150.0, "decimals": 9}


def run(kind, monkeypatch):
    monkeypatch.setattr(service_shops, "chqara_offers", lambda text: [OFFER])
    monkeypatch.setattr(service_shops, "crypto_offers",
                        lambda text: ([COIN], {"fee_percent": 1.5, "min_gel": 5, "max_gel": 5000, "live": False}))
    monkeypatch.setattr(service_shops, "chqara_account", lambda token: None)
    monkeypatch.setattr(state, "require_user", lambda: SimpleNamespace(id="u1", name="ნინო"))
    monkeypatch.setattr(addresses, "for_user", lambda uid: [])
    monkeypatch.setattr(devnet_wallets, "address_for_user", lambda uid: None)
    at = AppTest.from_string(SCRIPT.replace("KIND", repr(kind)), default_timeout=10).run()
    assert not at.exception
    return at


def test_chqara_offer_has_order_button_and_asks_to_sign_in(monkeypatch):
    at = run("chqara", monkeypatch)
    button = at.button(key="svc_chqara_8_3")
    assert button.label == "შეკვეთა"
    button.click().run()
    assert not at.exception
    assert any("შედით „ჩქარაში“" in info.value for info in at.info)


def test_crypto_offer_opens_buy_form(monkeypatch):
    at = run("crypto", monkeypatch)
    at.button(key="svc_crypto_SOL").click().run()
    assert not at.exception
    assert any(t.label == "ბარათის ნომერი" for t in at.text_input)


def test_reply_kind():
    assert service_shops.reply_kind("**ჩქარა · Delivery**\n\n- x") == "chqara"
    assert service_shops.reply_kind("**Crypto Shop**\n\n- SOL") == "crypto"
    assert service_shops.reply_kind("ჩვეულებრივი პასუხი") is None


def test_signed_in_chqara_order_needs_confirm_and_lands_in_chat(monkeypatch):
    placed = []
    monkeypatch.setattr(service_shops, "chqara_offers", lambda text: [OFFER])
    monkeypatch.setattr(service_shops, "chqara_account", lambda token: {"name": "ნინო", "phone": "599123456"})
    monkeypatch.setattr(service_shops, "chqara_districts", lambda: ["ვაკე"])
    monkeypatch.setattr(service_shops, "chqara_quote", lambda *a: {
        "subtotal_minor": 700, "delivery_percent": 15, "delivery_fee_minor": 105, "total_minor": 805,
        "eta_minutes": 25, "min_order_ok": True, "venue": {"min_order_minor": 0}})
    monkeypatch.setattr(service_shops, "chqara_order", lambda token, order: placed.append(order) or {
        "number": "F-ABC123", "payment_status": "cash_on_delivery", "total_minor": 805,
        "delivery_fee_minor": 105, "eta_minutes": 25, "venue": {"name": "დილის ფინჯანი"}})
    monkeypatch.setattr(state, "require_user", lambda: SimpleNamespace(id="u1", name="ნინო"))
    monkeypatch.setattr(state, "persist", lambda: None)
    monkeypatch.setattr(addresses, "for_user", lambda uid: [])
    at = AppTest.from_string(SCRIPT.replace("KIND", repr("chqara")), default_timeout=10).run()
    at.button(key="svc_chqara_8_3").click().run()
    assert not at.exception and not placed
    fields = {t.label: t for t in at.text_input}
    fields["ქუჩა"].input("ჭავჭავაძე").run()
    fields = {t.label: t for t in at.text_input}
    fields["სახლის ნომერი"].input("12").run()
    confirm = next(b for b in at.button if b.label.startswith("ვადასტურებ"))
    confirm.click().run()
    assert not at.exception
    assert placed and placed[0]["payment_method"] == "cash" and placed[0]["card"] is None
    assert placed[0]["address"]["house_number"] == "12"
    assert "F-ABC123" in at.session_state["chat"][-1][1]
