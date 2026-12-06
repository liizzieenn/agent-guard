import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from agent.loop import Session, ShoppingAgent, ToolError


def test_footwear_intent_does_not_guess_size():
    guard = Mock()
    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main"]), llm=Mock())
    with pytest.raises(ToolError, match="ზომა"):
        agent._propose_intent(Session(), {"category": "footwear", "query_ka": "ფეხსაცმელი"})
    guard.propose_intent.assert_not_called()


@pytest.mark.parametrize("quote_size, advertised", [("43", ["42", "43"]), ("42", [])])
def test_footwear_quote_rejects_different_or_unverified_size(quote_size, advertised):
    merchant = SimpleNamespace(ids=["store_main"], call=AsyncMock())
    agent = ShoppingAgent(Mock(), merchant, llm=Mock())
    s = Session(intent={"constraints": {"item_hints": {"query_ka": "ფეხსაცმელი", "size": "42"}}},
                products={("store_main", "XS-1"): {"category": "footwear", "sizes": advertised}})
    with pytest.raises(ToolError, match="ზომა"):
        asyncio.run(agent._create_quote(s, {"merchant_id": "store_main", "sku": "XS-1", "quantity": 1,
                                            "size": quote_size}))
    merchant.call.assert_not_awaited()
