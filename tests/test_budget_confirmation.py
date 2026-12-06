"""Budget increase is approved only against the disclosed cart and exact total."""
import asyncio
from copy import deepcopy

import pytest

from tests.test_repeat_order import repeat
from tests.test_checkout_details import ADDRESS


@pytest.fixture
def checkout(repeat):
    agent, guard, s, quote, product, calls = repeat
    s.payment = None
    product["price"] = {"amount_minor": 300, "currency": "GEL"}
    quote["items"][0]["unit_price"] = product["price"]
    s.intent["state"]["status"] = "active"
    s.intent["constraints"]["max_total"] = {"amount_minor": 300, "currency": "GEL"}
    s.intent["natural_language_ka"] = "კალამი"
    s.intent["hitl_policy"] = {"over_budget_ask_up_to_pct": 20}
    s.carts["old_cart"]["total"] = {"amount_minor": 800, "currency": "GEL"}
    quote["total"] = s.carts["old_cart"]["total"]
    guard.create_cart.return_value["cart"]["total"] = quote["total"]
    guard.pay.return_value["amount"] = quote["total"]
    guard.get_mandate.side_effect = lambda _id: (
        deepcopy(s.intent) if _id == "old_intent" else {**s.intent, "state": {"status": "consumed"}}
    )
    s.log("intent_approved", intent_id="old_intent", demo_last4="1111")
    return agent, guard, s, quote


def test_explicit_consent_creates_new_limit_and_pays_without_delivery_form(checkout):
    agent, guard, s, _ = checkout
    assert agent._request_payment(s, "old_cart")["status"] == "budget_confirmation_required"
    assert "**8 ₾**" in agent._budget_question(s, s.pending)
    guard.pay.assert_not_called()
    assert asyncio.run(agent.send(s, "მაწყობს")) == "შეკვეთა გაფორმდა: №1002."
    guard.pay.assert_called_once()
    agent.user_data.repeat_demo_card.assert_called_once_with("account", "1111")
    body = guard.propose_intent.call_args.args[0]
    assert body["ship_to"] == ADDRESS and body["constraints"]["max_total"]["amount_minor"] == 800
    guard.approve_intent.assert_called_once_with("fresh_intent", method="test")
    assert s.pending is None and s.card is None
    assert ADDRESS["phone"] not in str(s.messages)
    agent.llm.assert_not_called()


def test_legacy_block_recovers_only_disclosed_total_and_reuses_selected_card(checkout):
    agent, guard, s, _ = checkout
    s.log("card_added", last4="1111")
    s.log("tool", name="request_payment", input={"cart_id": "old_cart"}, output={
        "status": "blocked", "reason_codes": ["OVER_BUDGET"],
    })
    s.messages.append({"role": "assistant", "content": "შეკვეთა 8₾ ღირს, ბიუჯეტი 3₾-ია."})
    assert asyncio.run(agent.send(s, "მაწყობს")) == "შეკვეთა გაფორმდა: №1002."
    guard.pay.assert_called_once()
    agent.llm.assert_not_called()


@pytest.mark.parametrize("change", ["fresh price", "item", "old mandate"])
def test_conditional_approval_stops_if_offer_changes(checkout, change):
    agent, guard, s, quote = checkout
    agent._request_payment(s, "old_cart")
    if change == "fresh price":
        quote["total"] = {"amount_minor": 900, "currency": "GEL"}
    elif change == "item":
        quote["items"] = [{**quote["items"][0], "sku": "MS-8"}]
    else:
        guard.get_mandate.side_effect = None
        guard.get_mandate.return_value = {"state": {"status": "revoked"}}
    assert "არაფერი შემიკვეთავს" in asyncio.run(agent.send(s, "მაწყობს"))
    guard.pay.assert_not_called()
    assert s.pending is None


def test_general_or_negative_answer_does_not_authorize(checkout):
    agent, guard, s, _ = checkout
    agent._request_payment(s, "old_cart")
    assert "**8 ₾**" in asyncio.run(agent.send(s, "მაწყობს?"))
    assert "არ გავაგრძელებ" in asyncio.run(agent.send(s, "არ მაწყობს"))
    guard.pay.assert_not_called()
    agent.llm.assert_not_called()
    assert s.pending is None


def test_no_saved_demo_card_opens_only_payment_choice(checkout):
    agent, guard, s, _ = checkout
    agent.user_data.repeat_demo_card.return_value = None
    agent._request_payment(s, "old_cart")
    assert "მხოლოდ გადახდის ბარათის" in asyncio.run(agent.send(s, "მაწყობს"))
    assert s.pending["kind"] == "card"
    guard.pay.assert_not_called()
    assert "№1002" in asyncio.run(agent.provide_card(s, {"number": "DEMO_ONLY"}))
    guard.pay.assert_called_once()
    agent.llm.assert_not_called()


def test_budget_consent_chat_input_stays_open_and_no_form(tmp_path, monkeypatch, checkout):
    from streamlit.testing.v1 import AppTest
    from tests.test_ui import APP, keys, page
    from ui import auth, state

    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "budget-chat.db"))
    user = auth.register("სატესტო", "budget@example.ge", "Local-Checkout-123")
    agent, guard, s, _ = checkout
    s.user_id = s.intent["user_id"] = user.id
    s.remember_delivery = False
    monkeypatch.setattr(state.store_accounts, "tokens", lambda _: dict(s.store_accounts))
    agent._request_payment(s, "old_cart")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["user"] = user
    at.session_state["agent"] = agent
    at.run().switch_page("pages/agent.py").run()
    at.session_state["session"] = s
    at.session_state["chat"] = [("assistant", agent._budget_question(s, s.pending))]
    at.run()
    assert not at.exception and not at.chat_input[0].disabled
    at.chat_input[0].set_value("მაწყობს").run()
    assert not at.exception and not at.error
    assert "შეკვეთა გაფორმდა" in page(at) and "<code>№1002</code>" in page(at)
    assert "intent_yes" not in keys(at) and "card_pay" not in keys(at)
    assert not any(key and key.startswith("checkout_details") for key in keys(at))
    guard.pay.assert_called_once()
