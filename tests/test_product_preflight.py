import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from agent.loop import Session, ShoppingAgent, ToolError


DETAILS = {
    "sku": "MS-42", "title_ka": "სმარტფონი 128 GB, შავი",
    "description_ka": "მოდელი A5, შავი, 128 GB.", "category": "electronics",
}
PROPOSAL = {
    "product_sku": "MS-42", "verified_details_ka": "A5, შავი, 128 GB",
    "query_ka": "შავი A5", "natural_language_ka": "შავი A5 მინდა",
    "category": "electronics", "payment_method": "cash_on_delivery",
    "max_total_gel": 500, "max_items": 1, "recipient_ka": "ნინო ბერიძე",
    "phone": "599000000", "city": "თბილისი", "address_ka": "ტესტის ქუჩა 1",
}
QUOTE = {"merchant_id": "store_main", "sku": "MS-42", "quantity": 1}


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    guard.propose_intent.side_effect = lambda body: {**body, "id": "intent42", "trace_id": "trace42"}
    merchant = AsyncMock(return_value=DETAILS)
    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main"], call=merchant), llm=Mock())
    return agent, guard, merchant, Session(store_accounts={"store_main": "test-only"})


def test_search_snippet_cannot_replace_details(shop):
    agent, guard, _, s = shop
    agent._inspect(s, "store_main", "search_products", DETAILS)
    with pytest.raises(ToolError, match="get_product"):
        agent._propose_intent(s, PROPOSAL)
    guard.propose_intent.assert_not_called()


def test_exact_product_is_in_user_approval_and_verified_again_for_quote(shop):
    agent, guard, merchant, s = shop
    asyncio.run(agent._get_product(s, "store_main", "MS-42"))
    agent._propose_intent(s, PROPOSAL)
    hints = guard.propose_intent.call_args.args[0]["constraints"]["item_hints"]
    assert hints["product_sku"] == "MS-42"
    assert hints["product_name_ka"] == DETAILS["title_ka"]
    assert hints["verified_details_ka"] == "A5, შავი, 128 GB"
    merchant.side_effect = [{**DETAILS, "price": {"amount_minor": 42100}},
                           {"quote_id": "q42", "merchant_id": "store_main", "items": [],
                            "shipping": {}, "total": {}, "delivery_eta": "", "expires_at": ""}]
    assert asyncio.run(agent._create_quote(s, QUOTE))["quote_id"] == "q42"
    assert [c.args[1] for c in merchant.await_args_list] == ["get_product", "get_product", "create_quote"]


@pytest.mark.parametrize("sku,update", [
    ("MS-43", {}), ("MS-42", {"description_ka": "მოდელი A5, ლურჯი, 128 GB."}),
    ("MS-42", {"is_active": False}),
])
def test_substitute_changed_or_unavailable_product_cannot_reach_quote(shop, sku, update):
    agent, _, merchant, s = shop
    asyncio.run(agent._get_product(s, "store_main", "MS-42"))
    agent._propose_intent(s, PROPOSAL)
    merchant.return_value = {**DETAILS, **update}
    with pytest.raises(ToolError):
        asyncio.run(agent._create_quote(s, {**QUOTE, "sku": sku}))
    assert all(c.args[1] == "get_product" for c in merchant.await_args_list)


def test_unrelated_quote_cannot_create_cart(shop):
    agent, guard, _, s = shop
    asyncio.run(agent._get_product(s, "store_main", "MS-42"))
    agent._propose_intent(s, PROPOSAL)
    s.quotes["wrong"] = {"merchant_id": "store_main", "items": [{"sku": "MS-43"}]}
    with pytest.raises(ToolError, match="დადასტურებული ნივთი"):
        agent._request_cart(s, "wrong")
    guard.create_cart.assert_not_called()


@pytest.mark.parametrize("user_reply, preference, success", [
    ("128 ზომის ქურთუკი მინდა", "", False),
    ("128 ზომის ქურთუკი მინდა", "შავი", False),
    ("ლურჯი მინდა", "ლურჯი", False),
    ("შავი მინდა", "შავი", True),
    ("ფერს მნიშვნელობა არ აქვს", "ფერს მნიშვნელობა არ აქვს", True),
])
def test_jacket_color_is_asked_and_verified_before_proposal(shop, user_reply, preference, success):
    agent, guard, merchant, s = shop
    merchant.return_value = {**DETAILS, "title_ka": "ბავშვის შავი ქურთუკი", "category": "clothing"}
    asyncio.run(agent._get_product(s, "store_main", "MS-42"))
    s.messages.append({"role": "user", "content": user_reply})
    proposal = {**PROPOSAL, "category": "clothing", "query_ka": "ბავშვის ქურთუკი", "size": "128",
                "color_preference_ka": preference}
    if success:
        agent._propose_intent(s, proposal)
        hints = guard.propose_intent.call_args.args[0]["constraints"]["item_hints"]
        assert hints["color_preference_ka"] == preference
    else:
        with pytest.raises(ToolError, match="ფერ"):
            agent._propose_intent(s, proposal)
        guard.propose_intent.assert_not_called()
