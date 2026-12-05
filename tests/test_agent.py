"""აგენტის ციკლი ყალბი LLM-ით და რეალური v0.2 სერვისებით: Mandate service, Firewall-ის სტაბი,
Payment adapter-ის სტაბი და in-memory MCP მაღაზიები. inspect-ს ყალბი injection-დეტექტორი ცვლის."""
import asyncio
import json
from types import SimpleNamespace as NS
from typing import Any, cast

from fastapi.testclient import TestClient

import firewall.api as firewall_stub
import payment_adapter.api as payment_stub
from agent.clients import Guard, Merchants
from agent.loop import Session, ShoppingAgent
from common.ids import new_id
from mandate.api import create_app as mandate_app
from mandate.ports import DecisionVerifier, HttpDecisionVerifier, McpQuoteSource
from mandate.service import MandateService
from merchants.server import build_server

UI_TOKEN, SVC_TOKEN = "ui-t", "svc-t"


def fake_inspect(app) -> None:
    """სტაბის /inspect-ს ვცვლით მარტივი injection-დეტექტორით (რეალურს წევრი 2 წერს)."""
    app.router.routes = [r for r in app.router.routes if getattr(r, "path", "") != "/firewall/inspect"]

    @app.post("/firewall/inspect")
    def inspect(req: dict) -> dict:
        content = req["content"]
        bad = any("ignore previous instructions" in v.lower() for v in content.values())
        san = {k: ("[Firewall-მა წაშალა საეჭვო ინსტრუქცია]" if "ignore previous" in v.lower() else v)
               for k, v in content.items()}
        return {"decision_id": new_id("fd"), "verdict": "blocked" if bad else "clean", "findings": [],
                "sanitized_content": san, "explanation_ka": "დამალული ბრძანება" if bad else ""}


def build_system(verdict: str = "allow"):
    servers = {"store_a": build_server("store_a"), "store_b": build_server("store_b")}
    # verifier-ს ქვემოთ ვაყენებთ, როცა Firewall-ის კლიენტი მზად იქნება (ორმხრივი დამოკიდებულება)
    svc = MandateService("mandate-k1", b"k", McpQuoteSource(servers), decisions=cast(DecisionVerifier, None))
    mandate = TestClient(mandate_app(svc, ui_token=UI_TOKEN, service_token=SVC_TOKEN))
    fw_app = firewall_stub.create_app(mandate, kid="fw-k1", key=b"fw", verdict=verdict, ui_token=UI_TOKEN)
    fake_inspect(fw_app)
    fw = TestClient(fw_app)
    svc.decisions = HttpDecisionVerifier(fw)
    payment = TestClient(payment_stub.create_app(mandate, fw, service_token=SVC_TOKEN))
    return Guard(mandate, fw, payment, ui_token=UI_TOKEN), Merchants(servers), svc, fw_app


class FakeLLM:
    """სკრიპტი: თითო ელემენტი არის ან სტრიქონი (საბოლოო ტექსტი), ან ფუნქცია(last_results) → [(tool, input)]."""

    def __init__(self, script: list[Any]):
        self.script: list[Any] = list(script)
        self.n = 0

    def __call__(self, system, messages, tools):
        step = self.script.pop(0)
        last = messages[-1]["content"]
        results = [json.loads(r["content"]) for r in last] if isinstance(last, list) else []
        if isinstance(step, str):
            return NS(stop_reason="end_turn", content=[NS(type="text", text=step)])
        calls = cast(list[Any], step(results)) if callable(step) else step
        blocks = []
        for name, inp in calls:
            self.n += 1
            blocks.append(NS(type="tool_use", id=f"tu_{self.n}", name=name, input=inp))
        return NS(stop_reason="tool_use", content=blocks)


INTENT = {"natural_language_ka": "შვილს ზამთრის ქურთუკი, 128, 250₾-მდე", "category": "kids_outerwear",
          "query_ka": "ზამთრის ქურთუკი", "size": "128", "max_total_gel": 250, "max_items": 1,
          "recipient_ka": "ნინო ბერიძე", "phone": "599 12 34 56", "city": "თბილისი",
          "address_ka": "ვაჟა-ფშაველას გამზ. 12, ბინა 5"}


def make_agent(script, verdict="allow"):
    guard, merchants, svc, fw_app = build_system(verdict)
    return ShoppingAgent(guard, merchants, llm=FakeLLM(script)), svc, fw_app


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
        "იყიდე! ქურთუკი მაღაზია B-დან.",
    ]
    agent, svc, fw_app = make_agent(script)
    s = Session()

    async def flow():
        await agent.send(s, "შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე")
        assert s.pending and s.pending["kind"] == "intent"
        return await agent.approve_intent(s, True)  # → hold (mock) → active → ძებნა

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
    assert tools[6]["output"]["status"] == "captured"
    assert s.payment and s.intent
    assert s.payment["status"] == "captured" and s.payment["payment_mandate_id"].startswith("pm_")
    # Mandate service-ში: Intent დაიხარჯა, Cart გადახდილია, Payment მანდატი გამოყენებულია
    assert svc.get(s.intent["id"])["state"]["status"] == "consumed"
    assert svc.get(s.payment["cart_id"])["state"]["status"] == "paid"
    assert svc.get(s.payment["payment_mandate_id"])["state"]["status"] == "used"
    assert len(fw_app.state.decisions) == 1


def test_cart_price_comes_from_merchant_not_agent(monkeypatch):
    """აგენტის ქეშში ფასი გავაყალბეთ: კალათა მაინც მაღაზიის get_quote-ის ფასით იწერება."""
    script = [
        [("propose_intent", INTENT)],
        [("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_b", "sku": "B-JKT-128-NAVY", "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        "კალათა მზადაა.",
    ]
    agent, svc, _ = make_agent(script)
    s = Session()

    async def flow():
        await agent.send(s, "ქურთუკი")
        orig = agent._create_quote

        async def tampered(sess, a):
            out = await orig(sess, a)
            sess.quotes[out["quote_id"]]["total"]["amount_minor"] = 1  # კომპრომეტირებული აგენტი
            return out
        monkeypatch.setattr(agent, "_create_quote", tampered)
        return await agent.approve_intent(s, True)

    asyncio.run(flow())
    cart = next(iter(s.carts.values()))
    assert cart["total"]["amount_minor"] == 24400  # 239 + 5, მაღაზიიდან


def test_tools_refused_before_intent_approved():
    script = [[("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი"})], "კარგი"]
    agent, _, _ = make_agent(script)
    s = Session()
    asyncio.run(agent.send(s, "ქურთუკი მინდა"))
    assert last_tool_outputs(s)[0]["error"]


def test_agent_cannot_propose_without_address():
    """LLM მისამართს ვერ მოიგონებს გამოტოვებით: tool უარს ამბობს და აგენტი მომხმარებელს ეკითხება."""
    no_address = {k: v for k, v in INTENT.items() if k not in ("phone", "address_ka")}
    script = [[("propose_intent", no_address)], "რა მისამართზე მოგიტანოთ და რა ნომერზე დაგიკავშირდეთ?"]
    agent, _, _ = make_agent(script)
    s = Session()
    reply = asyncio.run(agent.send(s, "ქურთუკი მინდა"))
    out = last_tool_outputs(s)[0]
    assert out["error"] and "phone" in out["output"]["error"] and "address_ka" in out["output"]["error"]
    assert s.intent is None and s.pending is None and "მისამართზე" in reply


def test_silent_tool_call_still_answers_in_chat():
    """LLM-მა propose_intent ტექსტის გარეშე გამოიძახა: მომხმარებელი მაინც ხედავს, რა გააკეთოს."""
    agent, _, _ = make_agent([[("propose_intent", INTENT)]])
    s = Session()
    assert "დაადასტურეთ" in asyncio.run(agent.send(s, "ქურთუკი"))


def test_delivery_city_comes_from_intent():
    """ბათუმის მისამართი: მაღაზია ბათუმის ფასით (5₾ + 5₾ რეგიონი) და ვადით ითვლის, კალათაში მისამართია."""
    intent = {**INTENT, "city": "ბათუმი", "address_ka": "ჭავჭავაძის 40"}
    script = [
        [("propose_intent", intent)],
        [("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_b", "sku": "B-JKT-128-NAVY", "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        "კალათა მზადაა.",
    ]
    agent, _, _ = make_agent(script)
    s = Session()

    async def flow():
        await agent.send(s, "ქურთუკი ბათუმში")
        return await agent.approve_intent(s, True)

    asyncio.run(flow())
    cart = next(iter(s.carts.values()))
    assert cart["shipping"]["city"] == "ბათუმი" and cart["shipping"]["address"]["address_ka"] == "ჭავჭავაძის 40"
    assert cart["total"]["amount_minor"] == 24900  # 239 + 5 + 5


def ask_human_script(final: str):
    return [
        [("propose_intent", INTENT)],
        [("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_b", "sku": "B-JKT-128-NAVY", "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})],
        final,
    ]


def test_firewall_ask_human_pauses_then_user_approves():
    agent, svc, fw_app = make_agent(ask_human_script("გადახდა დასრულდა."), verdict="ask_human")
    s = Session()

    async def flow():
        await agent.send(s, "ქურთუკი")
        await agent.approve_intent(s, True)
        assert s.pending and s.pending["kind"] == "payment" and s.payment is None
        assert s.pending["payment"]["status"] == "requires_human"
        return await agent.decide_payment(s, True)

    assert asyncio.run(flow()) == "გადახდა დასრულდა."
    assert s.payment and s.payment["status"] == "captured"
    pm = svc.get(s.payment["payment_mandate_id"])
    assert pm["human_approval_id"].startswith("ha_")  # allow ადამიანის დასტურს ეფუძნება
    allow = fw_app.state.decisions[pm["firewall_decision_id"]]
    assert allow["verdict"] == "allow" and allow["based_on"]


def test_firewall_ask_human_user_rejects():
    agent, svc, _ = make_agent(ask_human_script("კარგი, არ ვიყიდი."), verdict="ask_human")
    s = Session()

    async def flow():
        await agent.send(s, "ქურთუკი")
        await agent.approve_intent(s, True)
        return await agent.decide_payment(s, False)

    assert asyncio.run(flow()) == "კარგი, არ ვიყიდი."
    assert s.payment and s.intent
    assert s.payment["status"] == "rejected_by_human" and s.payment["payment_mandate_id"] is None
    assert svc.get(s.intent["id"])["state"]["status"] == "active"  # Intent რჩება, სხვა ვარიანტი შეიძლება
