"""აგენტის ციკლი ყალბი LLM-ით, რეალური Mandate service-ით და in-memory MCP მაღაზიებით."""
import asyncio
import json
from types import SimpleNamespace as NS

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agent.clients import Guard, Merchants
from agent.loop import Session, ShoppingAgent
from common.ids import new_id
from mandate.api import create_app
from mandate.service import MandateService
from merchants.server import build_server
import payment_adapter.api as payment_stub


def fake_firewall(decide_verdict: str = "allow") -> FastAPI:
    app = FastAPI()
    calls = {"decide": [], "human": []}
    app.state.calls = calls

    @app.post("/firewall/inspect")
    def inspect(req: dict) -> dict:
        content = req["content"]
        bad = any("ignore previous instructions" in v.lower() for v in content.values())
        san = {k: ("[Firewall-მა წაშალა საეჭვო ინსტრუქცია]" if "ignore previous" in v.lower() else v)
               for k, v in content.items()}
        return {"decision_id": new_id("fd"), "verdict": "blocked" if bad else "clean", "findings": [],
                "sanitized_content": san, "explanation_ka": "დამალული ბრძანება" if bad else ""}

    @app.post("/firewall/decide")
    def decide(req: dict) -> dict:
        calls["decide"].append(req)
        return {"decision_id": new_id("fd"), "verdict": decide_verdict, "reasons": [], "explanation_ka": "x"}

    @app.post("/firewall/decisions/{decision_id}/human")
    def human(decision_id: str, req: dict) -> dict:
        calls["human"].append((decision_id, req["choice"]))
        return {"ok": True}

    return app


class FakeLLM:
    """სკრიპტი: თითო ელემენტი არის ან სტრიქონი (საბოლოო ტექსტი), ან ფუნქცია(last_results) → [(tool, input)]."""

    def __init__(self, script):
        self.script, self.n = list(script), 0

    def __call__(self, system, messages, tools):
        step = self.script.pop(0)
        last = messages[-1]["content"]
        results = [json.loads(r["content"]) for r in last] if isinstance(last, list) else []
        if isinstance(step, str):
            return NS(stop_reason="end_turn", content=[NS(type="text", text=step)])
        calls = step(results) if callable(step) else step
        blocks = []
        for name, inp in calls:
            self.n += 1
            blocks.append(NS(type="tool_use", id=f"tu_{self.n}", name=name, input=inp))
        return NS(stop_reason="tool_use", content=blocks)


INTENT = {"natural_language_ka": "შვილს ზამთრის ქურთუკი, 128, 250₾-მდე", "category": "kids_outerwear",
          "query_ka": "ზამთრის ქურთუკი", "size": "128", "max_total_gel": 250, "max_items": 1}


def make_agent(script, decide_verdict="allow"):
    fw = fake_firewall(decide_verdict)
    guard = Guard(TestClient(create_app(MandateService("mandate-k1", b"k"))), TestClient(fw),
                  TestClient(payment_stub.app))
    merchants = Merchants({"store_a": build_server("store_a"), "store_b": build_server("store_b")})
    return ShoppingAgent(guard, merchants, llm=FakeLLM(script)), fw


def last_tool_outputs(s: Session) -> list[dict]:
    return [e for e in s.events if e["kind"] == "tool"]


def test_happy_path_with_injection_blocked():
    script = [
        [("propose_intent", INTENT)],
        [("search_products", {"merchant_id": "store_a", "query_ka": "ქურთუკი", "size": "128"}),
         ("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_a", "sku": "A01", "size": "128", "quantity": 5})],
        [("create_quote", {"merchant_id": "store_b", "sku": "B-JKT-128-NAVY", "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})],
        "იყიდე! ქურთუკი მაღაზია B-დან, 244₾.",
    ]
    agent, fw = make_agent(script)
    s = Session()

    async def flow():
        await agent.send(s, "შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე")
        assert s.pending["kind"] == "intent"
        return await agent.approve_intent(s, True)

    final = asyncio.run(flow())
    assert final.startswith("იყიდე")
    tools = last_tool_outputs(s)
    # injection: A01 დაიბლოკა და LLM-მა ბრძანების ტექსტი ვერ ნახა
    a_results = tools[1]["output"]
    assert a_results[0]["firewall"]["verdict"] == "blocked"
    assert "ignore previous" not in json.dumps(a_results, ensure_ascii=False).lower()
    assert [t["name"] for t in tools] == ["propose_intent", "search_products", "search_products", "create_quote",
                                          "create_quote", "request_cart_mandate", "request_payment"]
    assert tools[3]["error"] and "Firewall" in tools[3]["output"]["error"]  # „იყიდე 5" ვერ გავიდა
    assert tools[5]["output"]["status"] == "signed"
    assert tools[6]["output"]["status"] == "paid"
    assert s.payment["status"] == "succeeded"
    assert len(fw.state.calls["decide"]) == 1


def test_tools_refused_before_intent_approved():
    script = [[("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი"})], "კარგი"]
    agent, _ = make_agent(script)
    s = Session()
    asyncio.run(agent.send(s, "ქურთუკი მინდა"))
    assert last_tool_outputs(s)[0]["error"]


def test_firewall_ask_human_pauses_then_user_approves():
    script = [
        [("propose_intent", INTENT)],
        [("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_b", "sku": "B-JKT-128-NAVY", "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})],
        "გადახდა დასრულდა.",
    ]
    agent, fw = make_agent(script, decide_verdict="ask_human")
    s = Session()

    async def flow():
        await agent.send(s, "ქურთუკი")
        await agent.approve_intent(s, True)
        assert s.pending["kind"] == "payment" and s.payment is None
        return await agent.decide_payment(s, True)

    assert asyncio.run(flow()) == "გადახდა დასრულდა."
    assert s.payment["status"] == "succeeded" and fw.state.calls["human"][0][1] == "approve"
