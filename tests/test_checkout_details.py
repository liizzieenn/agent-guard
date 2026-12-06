"""A checkout form builds a draft; saved addresses are always an explicit selection."""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agent.clients import ToolError
from agent.loop import Session, ShoppingAgent
from ui.history import dump_session, load_session


ADDRESS = {"recipient_ka": "ტესტი მომხმარებელი", "phone": "555000012", "city": "თბილისი",
           "address_ka": "მაგალითის ქუჩა 12", "note_ka": "საცდელი"}


def prepared(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    guard.propose_intent.side_effect = lambda body: {
        **body, "id": "draft1", "trace_id": "test", "state": {"status": "pending_user"},
    }

    async def call(mid, tool, args):
        assert mid == "store_main"
        if tool == "create_quote":
            qty = args["items"][0]["quantity"]
            return {"merchant_id": mid, "items": [{"sku": "MS-3", "quantity": qty}],
                    "shipping": {"amount": {"amount_minor": 500, "currency": "GEL"}},
                    "total": {"amount_minor": 3500 * qty + 500, "currency": "GEL"}}
        assert tool == "get_product"
        return {"sku": "MS-3", "title_ka": "ტერმოსი", "category": "accessories",
                "price": {"amount_minor": 3500, "currency": "GEL"}}

    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main"], call=call),
                          llm=Mock(side_effect=AssertionError("Personal data must not go to the LLM")), checkout_forms=True)
    s = Session(store_accounts={"store_main": "fake-link"})
    s.pending = {"kind": "store_connection", "merchant_id": "store_main", "sku": "MS-3"}
    asyncio.run(agent.finish_store_connection(s, True))
    return agent, guard, s


def details(s, **kw):
    return {"form_id": s.pending["form_id"], "quantity": 1,
            "payment_method": "cash_on_delivery", **kw}


def test_first_checkout_form_creates_only_draft_without_pii_in_chat(monkeypatch):
    agent, guard, s = prepared(monkeypatch)
    assert s.pending["kind"] == "checkout_details" and not guard.propose_intent.called
    with pytest.raises(ToolError):
        asyncio.run(agent.submit_checkout_details(s, details(s, new_address=ADDRESS) | {"form_id": "old"}))
    asyncio.run(agent.submit_checkout_details(s, details(s, new_address=ADDRESS, remember=False)))
    assert s.pending["kind"] == "intent" and not s.remember_delivery
    assert not load_session(dump_session(s)).remember_delivery
    assert guard.propose_intent.call_args.args[0]["ship_to"] == ADDRESS
    assert s.messages == []
    assert s.pending["checkout_preview"]["total"]["amount_minor"] == 4000
    assert guard.propose_intent.call_args.args[0]["constraints"]["max_total"]["amount_minor"] == 4000
    guard.approve_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_repeat_requires_explicit_saved_address_and_rejects_unknown_id(monkeypatch):
    agent, guard, s = prepared(monkeypatch)
    s.saved_addresses = [dict(ADDRESS, address_id="mine")]
    with pytest.raises(ToolError):
        asyncio.run(agent.submit_checkout_details(s, details(s)))
    with pytest.raises(ToolError):
        asyncio.run(agent.submit_checkout_details(s, details(s, address_id="not-mine")))
    assert not guard.propose_intent.called
    asyncio.run(agent.submit_checkout_details(s, details(s, address_id="mine")))
    assert guard.propose_intent.call_args.args[0]["ship_to"] == ADDRESS
    guard.pay.assert_not_called()


def test_first_order_saved_after_confirmation_then_reused_in_fresh_chat(tmp_path, monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from tests.test_agent import FakeLLM
    from ui import addresses, auth, state

    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "checkout-flow.db"))
    user = auth.register("სატესტო", "repeat-checkout@example.ge", "Local-Checkout-123")
    monkeypatch.setattr(state.store_accounts, "tokens", lambda _uid: {"store_main": "fake-link"})
    agent, guard, s = prepared(monkeypatch)
    s.user_id = user.id
    agent.llm = FakeLLM(["მანდატი დადასტურდა."])
    guard.approve_intent.side_effect = lambda _id: {
        **s.intent, "approved_by": user.id, "state": {"status": "active"},
    }
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "ui" / "app.py"))
    at.session_state["user"] = user
    at.session_state["agent"] = agent
    at.run().switch_page("pages/agent.py").run()
    at.session_state["session"] = s
    at.session_state["chat"] = [("assistant", "შეავსეთ შეკვეთის დეტალები.")]
    at.run()
    key = "checkout_details_" + s.pending["form_id"]
    for widget, field in (("recipient", "recipient_ka"), ("phone", "phone"), ("city", "city"), ("street", "address_ka")):
        at.text_input(key=f"{key}_{widget}").set_value(ADDRESS[field])
    at.radio(key=f"{key}_payment").set_value("cash_on_delivery")
    at.button(key=f"{key}_submit").click().run()
    assert not at.exception
    assert s.pending["kind"] == "intent" and not addresses.for_user(user.id)
    assert ADDRESS["phone"] not in str(at.session_state["chat"])
    at.button(key="intent_yes").click().run()
    assert not at.exception
    stored = addresses.for_user(user.id)
    assert len(stored) == 1 and stored[0].phone == ADDRESS["phone"]
    assert ADDRESS["phone"] not in str(s.messages)
    at.button(key="new_chat").click().run()
    s2 = at.session_state["session"]
    assert s2 is not s
    s2.store_accounts = {"store_main": "fake-link"}
    s2.pending = {"kind": "store_connection", "merchant_id": "store_main", "sku": "MS-3"}
    asyncio.run(agent.finish_store_connection(s2, True))
    at.run()
    key2 = "checkout_details_" + s2.pending["form_id"]
    address_pick = at.radio(key=f"{key2}_address_pick")
    assert address_pick.value == stored[0].id
    assert "კი, გამოვიყენოთ ეს მისამართი" in address_pick.options
    assert not any(w.key == f"{key2}_phone" for w in at.text_input)
    at.radio(key=f"{key2}_payment").set_value("cash_on_delivery")
    at.button(key=f"{key2}_submit").click().run()
    assert not at.exception and s2.pending["kind"] == "intent"
    assert guard.propose_intent.call_args.args[0]["ship_to"]["phone"] == ADDRESS["phone"]
    guard.pay.assert_not_called()


def test_mismatched_read_only_quote_does_not_make_a_draft(monkeypatch):
    agent, guard, s = prepared(monkeypatch)
    original = agent.merchants.call

    async def calls(mid, tool, args):
        result = await original(mid, tool, args)
        if tool == "create_quote":
            result["items"][0]["quantity"] += 1
        return result

    agent.merchants.call = calls
    with pytest.raises(ToolError, match="ჯამი ვერ დადასტურდა"):
        asyncio.run(agent.submit_checkout_details(s, details(s, new_address=ADDRESS)))
    assert s.pending["kind"] == "checkout_details"
    guard.propose_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_changed_inline_price_requires_review_without_creating_draft(monkeypatch):
    agent, guard, s = prepared(monkeypatch)
    shown_quote = {"total": {"amount_minor": 3900, "currency": "GEL"},
                   "shipping": {"amount_minor": 500, "currency": "GEL"}}
    with pytest.raises(ToolError, match="ჯამი განახლდა"):
        asyncio.run(agent.submit_checkout_details(s, details(s, new_address=ADDRESS, shown_quote=shown_quote)))
    assert s.pending["kind"] == "checkout_details"
    guard.propose_intent.assert_not_called()
    guard.pay.assert_not_called()
