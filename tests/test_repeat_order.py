"""Repeat only from the previous completed order, with freshly verified identical terms."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agent.loop import Session, ShoppingAgent, _detail_hash
from tests.test_checkout_details import ADDRESS


def request(agent, s, text="კაი მეორე მინდა ეგეთი თერმოსი ზუსტად, იყიდე"):
    return asyncio.run(agent.send(s, text))


@pytest.fixture
def repeat(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("TBC_MODE", "mock")
    monkeypatch.delenv("PAYMENT_MODE", raising=False)
    guard = Mock()
    model = Mock(side_effect=AssertionError("Exact repeat must not be interpreted by the model"))
    user_data = Mock()
    user_data.repeat_demo_card.return_value = {"number": "DEMO_ONLY", "cvc": "test"}
    product = {"sku": "MS-3", "title_ka": "თერმოსი", "category": "other",
               "price": {"amount_minor": 3500, "currency": "GEL"}}
    item = {**product, "quantity": 1, "unit_price": product["price"], "attributes": {}}
    amount = {"amount_minor": 4000, "currency": "GEL"}
    shipping = {"amount": {"amount_minor": 500, "currency": "GEL"}, "address": ADDRESS}
    date = "2026-12-10T20:00:00Z"
    quote = {"merchant_id": "store_main", "quote_id": "quote_new", "items": [item], "shipping": shipping,
             "total": amount, "delivery_eta": date, "expires_at": date}
    old = {"id": "old_intent", "trace_id": "old_trace", "user_id": "account",
           "approved_by": {"method": "ui_click"}, "ship_to": ADDRESS, "state": {"status": "consumed"},
           "constraints": {"payment_method": "card_prepaid", "item_hints": {
               "product_sku": "MS-3", "product_details_hash": _detail_hash(product), "query_ka": "თერმოსი"}}}
    old_cart = {"id": "old_cart", "intent_id": "old_intent", "merchant": {"id": "store_main", "name_ka": "ყველაფერი"},
                "items": [item], "total": amount, "shipping": {**shipping, "delivery_eta": date}}
    old_pay = {"status": "captured", "cart_id": "old_cart", "order_id": "№1001", "card_last4": "1111",
               "amount": amount, "provider": {"mode": "merchant", "store_order_id": 1}}
    calls = []

    async def catalog(mid, name, params):
        calls.append((mid, name, params))
        return product if name == "get_product" else quote

    async def options(mid, account, order_id):
        assert (mid, account, order_id) == ("store_main", "test-session", 1)
        return {"status": "confirmed"}

    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main"], call=catalog, order_options=options),
                          llm=model, user_data=user_data, checkout_forms=True)
    s = Session(user_id="account", trace_id="old_trace", intent=old, carts={"old_cart": old_cart},
                payment=old_pay, store_accounts={"store_main": "test-session"})
    guard.inspect.return_value = {"verdict": "clean"}
    guard.propose_intent.side_effect = lambda body: {**body, "id": "fresh_intent", "trace_id": "fresh_trace",
                                                     "state": {"status": "pending_user"}}
    guard.approve_intent.side_effect = lambda *_args, **_kw: {
        **s.intent, "state": {"status": "active"}, "approved_by": {"method": "test"}}
    guard.get_mandate.side_effect = lambda _id: {**s.intent, "state": {"status": "consumed"}}
    guard.create_cart.return_value = {"status": "signed", "cart_id": "fresh_cart",
                                     "cart": {**old_cart, "id": "fresh_cart", "intent_id": "fresh_intent"}}
    guard.pay.return_value = {**old_pay, "cart_id": "fresh_cart", "order_id": "№1002", "payment_id": "new_payment"}
    return agent, guard, s, quote, product, calls


def test_repeat_creates_once_with_same_private_details_and_no_form(repeat):
    agent, guard, s, _, _, calls = repeat
    assert request(agent, s) == "იგივე შეკვეთა გაფორმდა: №1002."
    assert s.payment["order_id"] == "№1002"
    assert s.pending is None and s.card is None
    assert s.intent["id"] != "old_intent"
    assert s.intent["ship_to"] == ADDRESS and s.intent["constraints"]["max_total"]["amount_minor"] == 4000
    guard.approve_intent.assert_called_once_with("fresh_intent", method="test")
    guard.pay.assert_called_once_with("fresh_cart", {"account": "test-session",
                                                     "card": {"number": "DEMO_ONLY", "cvc": "test"}})
    assert {c[1] for c in calls} == {"get_product", "create_quote"}
    assert ADDRESS["phone"] not in str(s.messages)
    agent.llm.assert_not_called()


@pytest.mark.parametrize("change", ["price", "product", "card", "production", "wrong_account", "signed_address",
                                   "other_selected"])
def test_repeat_does_not_pay_if_prior_details_or_sandbox_cannot_be_verified(repeat, change, monkeypatch):
    agent, guard, s, quote, product, _ = repeat
    if change == "price":
        quote["total"] = {"amount_minor": 4100, "currency": "GEL"}
    elif change == "product":
        product["description_ka"] = "შეცვლილი მოდელი"
    elif change == "card":
        agent.user_data.repeat_demo_card.return_value = None
    elif change == "production":
        monkeypatch.setenv("TBC_MODE", "sandbox")
    elif change == "wrong_account":
        async def options(*_):
            return {"status": "unknown"}
        agent.merchants.order_options = options
    elif change == "signed_address":
        signed = deepcopy(guard.create_cart.return_value["cart"])
        signed["shipping"]["address"]["city"] = "ბათუმი"
        guard.create_cart.return_value["cart"] = signed
    elif change == "other_selected":
        s.selected_offer = ("store_main", "MS-4")
    text = "იგივე მიყიდე" if change == "other_selected" else "კაი მეორე მინდა ეგეთი თერმოსი ზუსტად, იყიდე"
    assert "არ გაფორმებულა" in (reply := request(agent, s, text)) or "არაფერი შემიკვეთავს" in reply
    guard.pay.assert_not_called()
    assert s.payment["order_id"] == "№1001" and s.intent["id"] == "old_intent"
    assert ((s.pending or {}).get("kind") == "repeat_confirm") if change == "price" else s.pending is None


@pytest.mark.parametrize("text", ["იგივე იყიდე?", "იგივე იყიდე მაგრამ 2 ცალი", "არ იყიდო იგივე",
                                 "იგივე იყიდე ხვალ", "ვიყიდო იგივე?", "იგივე იყიდე და მისამართი შეცვალე"])
def test_repeat_recognition_rejects_questions_negation_or_modified_terms(repeat, text):
    agent, guard, s, *_ = repeat
    assert not agent._same_order_command(s, text)
    guard.pay.assert_not_called()


def test_repeat_from_chat_app_places_new_receipt_without_opening_form(tmp_path, monkeypatch, repeat):
    from streamlit.testing.v1 import AppTest
    from tests.test_ui import APP, keys, page
    from ui import auth, history, state

    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "repeat-checkout.db"))
    user = auth.register("სატესტო", "repeat@example.ge", "Local-Checkout-123")
    agent, guard, s, _, product, _ = repeat
    s.user_id = s.intent["user_id"] = user.id
    product["title_ka"] = s.carts["old_cart"]["items"][0]["title_ka"] = "კალამი"
    s.intent["constraints"]["item_hints"]["product_details_hash"] = _detail_hash(product)
    s.remember_delivery = False
    monkeypatch.setattr(state.store_accounts, "tokens", lambda _: dict(s.store_accounts))
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["user"] = user
    at.session_state["agent"] = agent
    at.run().switch_page("pages/agent.py").run()
    at.session_state["session"] = s
    at.session_state["chat"] = [("user", "მინდა თერმოსი"), ("assistant", "გადახდა შესრულდა."),
                               ("user", "მადლობა"), ("assistant", "არაფრის.")]
    message = "მეორე მიყიდე იგივე კალამი ზუსტად"
    from agent.loop import PENDING_TEXT
    s.pending = {"kind": "checkout_details", "merchant_id": "store_main", "sku": "MS-3"}
    at.session_state["chat"] += [("user", message), ("assistant", PENDING_TEXT["checkout_details"])]
    at.run()
    assert s.pending is None and not at.chat_input[0].disabled
    guard.pay.assert_not_called()

    at.chat_input[0].set_value(message).run()
    assert not at.exception and not at.error
    rendered = page(at)
    assert rendered.index("<code>№1001</code>") < rendered.index(message) < rendered.index("<code>№1002</code>")
    assert not any(key and key.startswith("checkout_details") for key in keys(at))
    assert "intent_yes" not in keys(at) and "card_pay" not in keys(at)
    saved = history.get_chat(user.id, at.session_state["chat_id"])
    assert [item["after"] for item in saved.session.receipts] == [2, 8]
    guard.pay.assert_called_once()


@pytest.mark.parametrize("text", ["იგივე მიყიდე", "ზუსტად იგივე თერმოსი შემიკვეთე",
                                 "მეორე მიყიდე იგივე თერმოსი ზუსტად",
                                 "მიყიდე კიდევ ერთი ზუსტად იგივე თერმოსი",
                                 "გთხოვ, გაიმეორე ბოლო შეკვეთა"])
def test_natural_reorder_commands_match_the_previous_item(repeat, text):
    agent, _, s, *_ = repeat
    assert agent._same_order_command(s, text)


@pytest.mark.parametrize("text", ["იგივე კალამი მიყიდე", "არ მიყიდო იგივე", "იგივე მინდა",
                                 "იგივე მიყიდე სხვა მისამართზე", "იგივე მიყიდე?", "იგივე მიყიდე ხვალ",
                                 "ასეთი მიყიდე"])
def test_natural_reorder_needs_an_explicit_matching_purchase_command(repeat, text):
    agent, _, s, *_ = repeat
    assert not agent._same_order_command(s, text)
