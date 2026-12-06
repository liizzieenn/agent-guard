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


def test_hoodie_does_not_inherit_previous_products_limit(repeat):
    from agent.loop import _detail_hash

    agent, guard, s, _, _, _ = repeat
    s.intent = s.payment = None
    item = {"sku": "MS-2", "title_ka": "ჰაკათონის ჰუდი", "category": "ტანსაცმელი",
            "price": {"amount_minor": 8500, "currency": "GEL"}}
    key = ("store_main", "MS-2")
    s.products[key] = item
    s.inspected_details[key] = _detail_hash(item)
    s.messages = [{"role": "user", "content": "თერმოსი 35 ₾-მდე"},
                  {"role": "assistant", "content": "თერმოსი ვიპოვე."},
                  {"role": "user", "content": "ჰუდი მაჩვენე"}]
    agent._checkout_details(s, *key)
    assert s.pending["max_total_gel"] is None
    s.pending = None
    s.messages[-1]["content"] = "მაჩვენე ჰაკათონის ჰუდი მაქსიმუმ 95 ₾"
    agent._checkout_details(s, *key)
    assert s.pending["max_total_gel"] == 95
    guard.pay.assert_not_called()


def test_hoodie_90_gel_has_explicit_budget_button(tmp_path, monkeypatch, checkout):
    from agent.loop import _detail_hash
    from streamlit.testing.v1 import AppTest
    from tests.test_ui import APP, keys, page
    from ui import auth, state

    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "hoodie.db"))
    user = auth.register("სატესტო", "hoodie@example.ge", "Local-Checkout-123")
    agent, guard, s, quote = checkout
    s.user_id = s.intent["user_id"] = user.id
    s.remember_delivery = False
    product = {"sku": "MS-2", "title_ka": "ჰაკათონის ჰუდი", "category": "ტანსაცმელი",
               "price": {"amount_minor": 8500, "currency": "GEL"}}
    item = s.carts["old_cart"]["items"][0]
    item.update(product, unit_price=product["price"])

    async def catalog(mid, tool, args):
        return product if tool == "get_product" else quote

    agent.merchants.call = catalog
    s.intent["constraints"]["item_hints"].update(product_sku="MS-2", product_details_hash=_detail_hash(product))
    s.intent["constraints"]["max_total"]["amount_minor"] = 3500
    quote["total"]["amount_minor"] = 9000
    monkeypatch.setattr(state.store_accounts, "tokens", lambda _: dict(s.store_accounts))
    agent._request_payment(s, "old_cart")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["user"] = user
    at.session_state["agent"] = agent
    at.run().switch_page("pages/agent.py").run()
    at.session_state["session"] = s
    at.session_state["chat"] = [("assistant", agent._budget_question(s, s.pending))]
    at.run()
    assert not at.exception and "ჰაკათონის ჰუდი" in page(at)
    assert "90" in at.button(key="budget_yes_old_cart").label
    guard.pay.assert_not_called()
    at.button(key="budget_yes_old_cart").click().run()
    assert not at.exception and not at.error
    assert "budget_yes_old_cart" not in keys(at) and "intent_yes" not in keys(at)
    assert "№1002" in page(at)
    guard.pay.assert_called_once()


def test_card_to_solana_and_back_preserves_order_and_never_pays(checkout, monkeypatch):
    agent, guard, s, _ = checkout
    monkeypatch.setenv("STORE_SOLANA_CHECKOUT", "1")
    monkeypatch.setenv("STORE_SOLANA_PRIMARY", "1")
    monkeypatch.setenv("SOLANA_WALLET_STORE_MAIN", "devnet-test-wallet")
    s.intent["constraints"]["allowed_merchants"] = ["store_main"]
    s.pending = {"kind": "card", "cart_id": "old_cart"}
    s.card = {"number": "DEMO_ONLY"}
    old = deepcopy(s.intent)
    assert "solana_devnet" in agent.checkout_method_options(s)
    assert "Solana" in asyncio.run(agent.send(s, "სოლანათი გადავიხდი"))
    assert s.pending["kind"] == "intent" and s.card is None
    assert s.intent["ship_to"] == old["ship_to"]
    assert s.intent["constraints"] == {**old["constraints"], "payment_method": "solana_devnet"}
    guard.revoke.assert_called_once_with("old_intent")
    asyncio.run(agent.change_checkout_method(s, "card_prepaid", s.intent["id"]))
    assert s.intent["constraints"] == old["constraints"]
    assert s.intent["ship_to"] == ADDRESS and s.pending["kind"] == "intent"
    guard.approve_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_cannot_switch_while_devnet_transfer_awaits_verification(checkout, monkeypatch):
    agent, guard, s, _ = checkout
    monkeypatch.setenv("STORE_SOLANA_CHECKOUT", "1")
    monkeypatch.setenv("STORE_SOLANA_PRIMARY", "1")
    monkeypatch.setenv("SOLANA_WALLET_STORE_MAIN", "devnet-test-wallet")
    s.intent["constraints"]["allowed_merchants"] = ["store_main"]
    s.pending = {"kind": "solana_verify"}
    assert agent.checkout_method_options(s) == []
    with pytest.raises(Exception, match="შეცვლა"):
        asyncio.run(agent.change_checkout_method(s, "solana_devnet", s.intent["id"]))
    guard.propose_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_switch_fails_closed_when_old_mandate_cannot_be_revoked(checkout, monkeypatch):
    from agent.clients import ToolError
    agent, guard, s, _ = checkout
    monkeypatch.setenv("STORE_SOLANA_CHECKOUT", "1")
    monkeypatch.setenv("STORE_SOLANA_PRIMARY", "1")
    monkeypatch.setenv("SOLANA_WALLET_STORE_MAIN", "devnet-test-wallet")
    s.intent["constraints"]["allowed_merchants"] = ["store_main"]
    original = deepcopy(s.intent)

    def revoke(mandate_id, **kwargs):
        if mandate_id == original["id"]:
            raise ToolError("old mandate already processed")

    guard.revoke.side_effect = revoke
    with pytest.raises(ToolError):
        asyncio.run(agent.change_checkout_method(s, "solana_devnet", original["id"]))
    assert s.intent == original
    guard.revoke.assert_any_call("fresh_intent", missing_ok=True)
    guard.approve_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_card_view_offers_solana_switch_and_keeps_details(tmp_path, monkeypatch, checkout):
    from streamlit.testing.v1 import AppTest
    from tests.test_ui import APP
    from ui import auth, state

    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "switch.db"))
    monkeypatch.setenv("STORE_SOLANA_CHECKOUT", "1")
    monkeypatch.setenv("STORE_SOLANA_PRIMARY", "1")
    monkeypatch.setenv("SOLANA_WALLET_STORE_MAIN", "devnet-test-wallet")
    user = auth.register("სატესტო", "switch@example.ge", "Local-Checkout-123")
    agent, guard, s, _ = checkout
    s.user_id = s.intent["user_id"] = user.id
    s.intent["constraints"]["allowed_merchants"] = ["store_main"]
    s.pending = {"kind": "card", "cart_id": "old_cart", "merchant_id": "store_main",
                 "amount": {"amount_minor": 800, "currency": "GEL"}}
    s.remember_delivery = False
    monkeypatch.setattr(state.store_accounts, "tokens", lambda _: dict(s.store_accounts))
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["user"] = user
    at.session_state["agent"] = agent
    at.run().switch_page("pages/agent.py").run()
    at.session_state["session"] = s
    at.session_state["chat"] = [("assistant", "აირჩიეთ გადახდის მეთოდი.")]
    at.run()
    assert not at.exception
    assert at.button(key="switch_rail_card_prepaid_old_intent").disabled
    at.button(key="switch_rail_solana_devnet_old_intent").click().run()
    assert not at.exception and not at.error
    assert at.button(key="switch_rail_solana_devnet_fresh_intent").disabled
    assert not at.button(key="switch_rail_card_prepaid_fresh_intent").disabled
    assert at.session_state["session"].intent["ship_to"] == ADDRESS
    assert at.session_state["session"].pending["kind"] == "intent"
    guard.approve_intent.assert_not_called()
    guard.pay.assert_not_called()
