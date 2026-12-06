import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agent.loop import Session, ShoppingAgent
from agent.clients import ToolError
from tests.test_agent import FakeLLM


@pytest.fixture(autouse=True)
def jury(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")


def test_block_automatically_checks_other_catalogs_without_checkout():
    guard = Mock()
    guard.inspect.side_effect = lambda req: {"verdict": "blocked" if req["source"]["ref"] == "B-1" else "clean"}
    requests = []
    query = {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128", "max_price_gel": 250}

    async def call(mid, tool, args):
        requests.append((mid, tool, args))
        if mid == "store_a":
            raise ToolError("catalog offline")
        return [{"sku": "B-1" if mid == "store_b" else "MS-1", "title_ka": "ქურთუკი", "sizes": ["128"]}]

    def check_payload(results):
        fallback = results[0]["fallback_search"]
        assert len(fallback["checked"]) == 1 and len(fallback["unavailable"]) == 1
        assert [p["sku"] for p in fallback["candidates"]] == ["MS-1"]
        return []  # The tool loop already did the read-only work before the model replies.

    def model(system, messages, tools):
        if len(requests) == 0:
            return FakeLLM([[("search_products", query)]])(system, messages, tools)
        import json
        check_payload([json.loads(r["content"]) for r in messages[-1]["content"]])
        return FakeLLM(["უსაფრთხო ვარიანტი ვნახე."])(system, messages, tools)

    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_b", "store_a", "store_main", "store_c"], call=call), llm=model)
    s = Session(removed_stores={"store_c"})
    assert asyncio.run(agent.send(s, "ქურთუკი მინდა")) == "უსაფრთხო ვარიანტი ვნახე."
    assert [m for m, _, _ in requests] == ["store_b", "store_a", "store_main"]
    assert all(tool == "search_products" and args == {
        "query_ka": "ქურთუკი", "size": "128", "max_price_minor": 25000} for _, tool, args in requests)
    assert ("store_b", "B-1") in s.blocked
    guard.propose_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_all_blocked_or_empty_reports_no_safe_alternative():
    guard = Mock()
    guard.inspect.return_value = {"verdict": "blocked"}

    async def call(mid, tool, args):
        return [{"sku": "x", "title_ka": "ქურთუკი"}] if mid == "store_main" else []

    def check_payload(payload):
        fallback = payload[0]["fallback_search"]
        assert fallback["candidates"] == [] and fallback["unavailable"] == []
        assert "ვერ ვიპოვე" in fallback["note"]
        return []

    class FinalModel(FakeLLM):
        def __call__(self, system, messages, tools):
            if self.n:
                import json
                check_payload([json.loads(r["content"]) for r in messages[-1]["content"]])
            return super().__call__(system, messages, tools)

    llm = FinalModel([[("search_products", {"merchant_id": "store_main", "query_ka": "ქურთუკი"})],
                      "Firewall-მა დაბლოკა."])
    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main", "store_b"], call=call), llm=llm)
    assert "ვერ ვიპოვე" in asyncio.run(agent.send(Session(), "ქურთუკი მინდა"))


@pytest.mark.parametrize("second_unavailable", [False, True])
def test_empty_after_firewall_block_is_visible_even_when_model_returns_blank(second_unavailable):
    guard = Mock()
    guard.inspect.return_value = {"verdict": "blocked"}

    async def call(mid, tool, args):
        if mid == "store_main":
            return [{"sku": "x", "title_ka": "ქურთუკი"}]
        if mid == "store_c" and second_unavailable:
            raise ToolError("catalog offline")
        return []

    script = [[("search_products", {"merchant_id": "store_main", "query_ka": "ქურთუკი"})], "  "]
    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main", "store_b", "store_c"], call=call), llm=FakeLLM(script))
    reply = asyncio.run(agent.send(Session(), "ქურთუკი მინდა"))
    assert "ვერ ვიპოვე" in reply
    assert ("ძიება სრულად ვერ დავასრულე" in reply) == second_unavailable
    guard.pay.assert_not_called()


def test_empty_food_search_checks_other_stores_and_shows_only_plain_result():
    guard = Mock()
    checked = []

    async def call(mid, tool, args):
        checked.append(mid)
        assert tool == "search_products"
        assert args["query_ka"] == "კაპუჩინო და კრუასანი"
        assert args["max_price_minor"] == 2500
        return [{"sku": "THERMOS", "title_ka": "თერმოსი"}] if mid == "store_main" else []

    script = [[("search_products", {"merchant_id": "store_main", "query_ka": "კაპუჩინო და კრუასანი",
                                     "max_price_gel": 25})],
              "ჟიურის რეჟიმში სხვა მაღაზიებს არ ვამოწმებ. აი, თერმოსი."]
    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_main", "store_b", "store_c"], call=call), llm=FakeLLM(script))
    reply = asyncio.run(agent.send(Session(removed_stores={"store_c"}), "კაპუჩინო და კრუასანი 25 ₾-მდე"))
    assert checked == ["store_main", "store_b"]
    assert reply == "თქვენი მოთხოვნის შესაბამისი ვარიანტი ვერ ვიპოვე."
    guard.inspect.assert_not_called()
    guard.pay.assert_not_called()


def test_agent_removes_checkout_policy_but_keeps_exact_product_seller():
    offer = "„ყველაფერში“ ვიპოვე შავი ფეხსაცმელი 129 ₾-ად."
    follow_up = "თუ გირჩევნიათ, სხვა ფერსაც მოვძებნი."
    reply = chr(10).join(("შეკვეთას მხოლოდ „ყველაფრიდან“ ვამზადებ.", offer,
                          "სხვა მაღაზიებს მხოლოდ ვადარებ.", follow_up))
    agent = ShoppingAgent(Mock(), SimpleNamespace(ids=["store_main"]), llm=FakeLLM([reply]))
    assert asyncio.run(agent.send(Session(), "ფეხსაცმელი მინდა")) == chr(10).join((offer, follow_up))


def test_read_only_typed_query_is_not_limited_to_demo_products():
    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    requests = []

    async def call(mid, tool, args):
        requests.append((mid, tool, args))
        sku, name = ("GRINDER", "ყავის საფქვავი") if mid == "store_b" else ("CUP", "ყავის ჭიქა")
        return [{"sku": sku, "title_ka": name, "price": {"amount_minor": 3000, "currency": "GEL"}}]

    model = Mock(side_effect=AssertionError("Simple browse must not wait for the model"))
    offers = ShoppingAgent(guard, SimpleNamespace(ids=["store_b", "store_a", "store_c"], call=call), llm=model)
    s = Session(trusted={"store_b", "store_a", "store_c"}, removed_stores={"store_c"})
    asyncio.run(offers.send(s, "მაჩვენე ყავის საფქვავი"))
    assert sorted(mid for mid, _, _ in requests) == ["store_a", "store_b"]
    assert all(tool == "search_products" and args["query_ka"] == "ყავის საფქვავი" for _, tool, args in requests)
    assert [p["sku"] for p in s.recommendations] == ["GRINDER"]
    assert not s.intent and not s.pending and not s.payment
    guard.pay.assert_not_called()


def test_successful_model_search_compares_other_trusted_catalogs():
    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    requests = []

    async def call(mid, tool, args):
        requests.append((mid, tool, args))
        return [{"sku": mid, "title_ka": "სამაგიდო სანათი", "price": {"amount_minor": 3000, "currency": "GEL"}}]

    def verify(results):
        assert [p["sku"] for p in results[0]["fallback_search"]["candidates"]] == ["store_main"]
        return []

    agent = ShoppingAgent(guard, SimpleNamespace(ids=["store_a", "store_main", "store_b"], call=call),
                          llm=FakeLLM([[("search_products", {"merchant_id": "store_a", "query_ka": "სანათი"})],
                                       verify, "ვიპოვე სამაგიდო სანათი."]))
    s = Session(trusted={"store_a", "store_main"})
    asyncio.run(agent.send(s, "ფასები მაინტერესებს სამაგიდო სანათისთვის"))
    assert [mid for mid, _, _ in requests] == ["store_a", "store_main"]
    assert not s.payment and not s.intent
    guard.pay.assert_not_called()
