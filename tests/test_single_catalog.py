import asyncio
from unittest.mock import Mock

from agent import cli
from agent.clients import ToolError
from tests.test_agent import FakeLLM
from ui import state


def test_web_only_exposes_main_catalog_and_never_falls_back(monkeypatch):
    from agent.loop import Session, ShoppingAgent

    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    scripted = FakeLLM([[("search_products", {"merchant_id": "store_a", "query_ka": "ფოტოკამერა"})],
                        "შემოწმებულ კატალოგში ვარიანტი ვერ ვიპოვე."])
    created = []

    def factory(network_guard, merchants, user_data=None, **kwargs):
        created.append(merchants)
        return ShoppingAgent(guard, merchants, llm=scripted, user_data=user_data, **kwargs)

    monkeypatch.setattr(cli, "ShoppingAgent", factory)
    agent = state.build_agent()
    assert list(created[0].targets) == ["store_main"]
    assert all(ref != "store_a" for ref in agent.merchants.ids)

    class FakeMCP:
        def __init__(self, target):
            assert target == created[0].targets["store_main"]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def call_tool(self, name, params):
            assert name == "search_products"
            return type("Response", (), {"is_error": False, "structured_content": [], "content": []})()

    monkeypatch.setattr("agent.clients.Client", FakeMCP)

    async def try_other():
        try:
            await agent.merchants.call("store_a", "search_products", {"query_ka": "ფოტოკამერა"})
        except ToolError:
            return
        raise AssertionError("Unconfigured catalog was queried")

    asyncio.run(try_other())
    s = Session()
    assert "ვერ ვიპოვე" in asyncio.run(agent.send(s, "მაჩვენე ფოტოკამერა"))
    assert not s.recommendations and not s.payment
