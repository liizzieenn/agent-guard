"""დავალება 2: გადახდის გზა — ბარათით წინასწარ, ბარათით კურიერთან, ნაღდით კურიერთან.

გზა მიზანშია და ხელმოწერილია; ძებნა მხოლოდ იმ სანდო მაღაზიებშია, რომლებიც ამ გზას იღებენ; კურიერთან
გადახდისას ბარათზე არაფერი იბლოკება და TBC არ მონაწილეობს (შეკვეთა: pay_on_delivery)."""
import asyncio
import copy

import pytest
from streamlit.testing.v1 import AppTest

from agent.clients import Merchants
from agent.loop import Session, ShoppingAgent
from common.errors import ServiceError
from mandate.models import ProposeIntentRequest
from merchants.server import build_server
from tests.conftest import INTENT_REQ
from tests.test_agent import INTENT, FakeLLM, build_system, last_tool_outputs
from tests.test_firewall_decide import SOURCE, audit_log, fw, verifier  # noqa: F401  (fixtures)
from tests.test_firewall_decide import cart_doc, codes, decide, decide_req, intent_doc
from tests.test_mandate_service import paid_mandate
from tests.test_ui import ADDRESS, APP, ASK_ADDRESS, keys, page
from ui import auth

CASH = {**INTENT, "payment_method": "cash_on_delivery"}
CARD_COURIER = {**INTENT, "payment_method": "card_on_delivery"}


def buy_script(intent: dict, final: str = "შეკვეთილია.") -> list:
    return [
        [("propose_intent", intent)],
        [("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_b", "sku": "B02", "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})],
        final,
    ]


def run_purchase(intent: dict, trusted=None):
    guard, merchants, svc, fw_app = build_system()
    agent = ShoppingAgent(guard, merchants, llm=FakeLLM(buy_script(intent)))
    s = Session(trusted=trusted)

    async def flow():
        await agent.send(s, "ქურთუკი")
        assert s.pending and s.pending["kind"] == "intent"
        return await agent.approve_intent(s, True)

    return asyncio.run(flow()), s, svc


# ---------- აგენტი: სამივე გზა ----------

def test_card_prepaid_holds_and_captures():
    final, s, svc = run_purchase(INTENT)
    assert s.intent and s.payment
    c = s.intent["constraints"]
    assert c["payment_method"] == "card_prepaid" and c["allowed_merchants"] == ["store_a", "store_b", "store_c"]
    assert s.intent["funding"]["mode"] == "preauth_hold"
    assert any(e["kind"] == "hold" for e in s.events)
    assert s.payment["status"] == "captured"


@pytest.mark.parametrize("intent", [CASH, CARD_COURIER], ids=["cash", "card_on_delivery"])
def test_on_delivery_no_hold_and_order_without_tbc(intent):
    final, s, svc = run_purchase(intent, trusted=["store_a", "store_b"])
    assert final == "შეკვეთილია." and s.intent and s.payment
    c = s.intent["constraints"]
    assert c["payment_method"] == intent["payment_method"]
    assert c["allowed_merchants"] == ["store_b"]  # store_a მხოლოდ წინასწარ იღებს
    assert s.intent["funding"] == {"mode": "on_delivery", "hold_amount": None}
    assert not any(e["kind"] == "hold" for e in s.events)  # ბარათზე არაფერი დაბლოკილა
    assert s.payment["status"] == "pay_on_delivery" and s.payment["order_id"].startswith("ord_")
    assert s.payment["provider"]["mode"] == "on_delivery"
    pm = svc.get(s.payment["payment_mandate_id"])
    assert pm["funding"]["mode"] == "on_delivery" and pm["funding"]["provider"] == "courier"
    assert svc.status(s.payment["cart_id"]) == "ordered"
    assert svc.status(s.intent["id"]) == "consumed"


def test_payment_method_is_required():
    no_method = {k: v for k, v in INTENT.items() if k != "payment_method"}
    agent = ShoppingAgent(*build_system()[:2], llm=FakeLLM([[("propose_intent", no_method)], "როგორ გსურთ გადახდა?"]))
    s = Session()
    assert asyncio.run(agent.send(s, "ქურთუკი")) == "როგორ გსურთ გადახდა?"
    out = last_tool_outputs(s)[0]
    assert out["error"] and "ბარათით წინასწარ" in out["output"]["error"] and s.intent is None


def test_no_trusted_store_takes_method():
    agent = ShoppingAgent(*build_system()[:2], llm=FakeLLM([[("propose_intent", CASH)], "ვერ მოხერხდა."]))
    s = Session(trusted=["store_a"])
    asyncio.run(agent.send(s, "ქურთუკი"))
    out = last_tool_outputs(s)[0]
    assert out["error"] and "ნაღდით კურიერთან" in out["output"]["error"] and s.intent is None


def test_discover_shows_payment_methods():
    agent = ShoppingAgent(*build_system()[:2], llm=FakeLLM([[("discover_stores", {})], "კარგი"]))
    s = Session(trusted=["store_a", "store_b"])
    asyncio.run(agent.send(s, "ქურთუკი"))
    out = last_tool_outputs(s)[0]["output"]
    assert out["trusted"][1]["payment_methods"] == ["card_prepaid", "card_on_delivery", "cash_on_delivery"]


# ---------- მაღაზია ----------

def test_store_shows_methods_on_product_and_quote():
    m = Merchants({mid: build_server(mid) for mid in ("store_a", "store_b", "store_c")})

    async def run():
        sets = []
        for mid in ("store_a", "store_b", "store_c"):
            p = (await m.call(mid, "search_products", {"query_ka": "ქურთუკი"}))[0]
            q = await m.call(mid, "create_quote", {"items": [{"sku": p["sku"], "quantity": 1}]})
            assert p["payment_methods"] == q["payment_methods"]
            sets.append(tuple(q["payment_methods"]))
        assert len(set(sets)) == 3  # სამივე მაღაზიას განსხვავებული ნაკრები აქვს
    asyncio.run(run())


# ---------- Firewall: PAYMENT_METHOD_NOT_SUPPORTED ----------

def method_intent(method: str) -> dict:
    intent = intent_doc()
    intent["constraints"]["payment_method"] = method
    return intent


def test_firewall_blocks_unsupported_method(fw):
    intent = method_intent("cash_on_delivery")
    cart = cart_doc(intent, merchant={"id": "store_a", "name_ka": "პატარა მთა"})
    intent["constraints"]["allowed_merchants"] = ["store_a", "store_b"]
    res = decide(fw, decide_req(intent, cart))
    assert res["verdict"] == "block" and codes(res) == ["PAYMENT_METHOD_NOT_SUPPORTED"]
    assert "ნაღდით კურიერთან" in res["explanation_ka"]


def test_firewall_uses_merchant_quote_methods_too(fw):
    intent = method_intent("cash_on_delivery")
    cart = cart_doc(intent)  # store_b რეესტრში იღებს, მაგრამ ახალი quote ამბობს, რომ აღარ
    fresh = {"quote_id": "q_b_7781", "total": cart["total"], "payment_methods": ["card_prepaid"]}
    assert "PAYMENT_METHOD_NOT_SUPPORTED" in codes(decide(fw, decide_req(intent, cart, fresh_quote=fresh)))


def test_firewall_allows_supported_method(fw):
    intent = method_intent("cash_on_delivery")
    fresh = {"quote_id": "q_b_7781", "total": {"amount_minor": 24900, "currency": "GEL"},
             "payment_methods": ["card_prepaid", "cash_on_delivery"]}
    assert decide(fw, decide_req(intent, cart_doc(intent), fresh_quote=fresh))["verdict"] == "allow"


# ---------- Mandate service ----------

def test_on_delivery_intent_skips_funding(svc):
    req = copy.deepcopy(INTENT_REQ)
    req["constraints"]["payment_method"] = "card_on_delivery"
    doc = svc.propose_intent(ProposeIntentRequest.model_validate(req))
    assert doc["funding"] == {"mode": "on_delivery", "hold_amount": None}
    approved = svc.approve_intent(doc["id"])
    assert approved["state"]["status"] == "active" and approved["signature"]


def test_prepaid_payment_cannot_be_closed_as_on_delivery(svc, decisions):
    pm = paid_mandate(svc, decisions)
    with pytest.raises(ServiceError) as e:
        svc.payment_outcome(pm["id"], "pay_on_delivery")
    assert e.value.code == "OUTCOME_MODE_MISMATCH"


# ---------- UI ----------

@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "test.db"))


def test_ui_cash_on_delivery(db):
    guard, merchants, _, _ = build_system()
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = ShoppingAgent(guard, merchants, llm=FakeLLM([ASK_ADDRESS] + buy_script(CASH)))
    at.session_state["user"] = auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")
    at.run()
    at.switch_page("pages/agent.py").run()
    at.chat_input[0].set_value("შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250 ₾-მდე").run()
    at.chat_input[0].set_value(ADDRESS).run()
    text = page(at)
    assert "ნაღდით კურიერთან" in text and "თანხას კურიერი მიიღებს" in text
    at.button(key="intent_yes").click().run()
    assert not at.exception and "pay_yes" not in keys(at)
    text = page(at)
    assert "შეკვეთილია, გადახდა კურიერთან" in text and "ord_" in text
