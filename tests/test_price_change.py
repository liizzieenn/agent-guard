"""დავალება 1: ფასი კალათის ხელმოწერის შემდეგ შეიცვალა → ახალი შეთავაზება → ადამიანის დასტური.

ძველი ფასით ხელმოწერილ კალათას ახალი ფასით არასდროს ვიხდით: Firewall ძველ კალათას PRICE_CHANGED-ით
ბლოკავს, ახალი კალათა (replaces_cart_id) კი PRICE_REQUOTED-ით ask_human-ზე გადის."""
import asyncio

import pytest
from streamlit.testing.v1 import AppTest

from agent.loop import Session, ShoppingAgent
from mandate.models import CartRequest
from tests.test_agent import INTENT, FakeLLM, build_system, last_tool_outputs
from tests.test_firewall_decide import FW_KEYS, cart_doc, codes, decide, intent_doc  # noqa: F401
from tests.test_firewall_decide import SOURCE, audit_log, fw, verifier  # noqa: F401  (fixtures)
from tests.test_mandate_service import active_intent, signed_cart
from tests.test_ui import ADDRESS, APP, ASK_ADDRESS, keys, page
from firewall.api import Loaded
from ui import auth

BUMP = "B02"


# ---------- Firewall: PRICE_REQUOTED ----------

def requote_req(old_total=24400, new_total=24900, old_intent="im_1", old_present=True) -> dict:
    intent = intent_doc()
    old = cart_doc(intent, unit=old_total - 1000, id="cm_old")
    old["intent_id"] = old_intent
    new = cart_doc(intent, unit=new_total - 1000, id="cm_new", replaces_cart_id="cm_old")
    fresh = {"quote_id": "q_b_7781", "total": new["total"]}
    SOURCE.docs["cm_new"] = Loaded(intent, new, [], fresh, old if old_present else None)
    return {"trace_id": "tr_1", "action": "pay", "cart_id": "cm_new"}


def test_requote_asks_human_with_old_and_new_price(fw):
    res = decide(fw, requote_req())
    assert res["verdict"] == "ask_human" and codes(res) == ["PRICE_REQUOTED"]
    assert "244₾ → 249₾" in res["explanation_ka"]
    assert res["human_prompt"]["title_ka"] == "დაადასტურეთ 249₾ გადახდა?"


def test_requote_same_price_is_allowed(fw):
    assert decide(fw, requote_req(24400, 24400))["verdict"] == "allow"


def test_requote_over_budget_still_blocks(fw):
    res = decide(fw, requote_req(24400, 31000))  # ლიმიტი 250₾, 310₾ = +24% > 20%
    assert res["verdict"] == "block" and {"PRICE_REQUOTED", "OVER_BUDGET"} <= set(codes(res))


@pytest.mark.parametrize("kw", [{"old_intent": "im_other"}, {"old_present": False}])
def test_requote_of_foreign_or_missing_cart_blocks(fw, kw):
    res = decide(fw, requote_req(**kw))
    assert res["verdict"] == "block" and "CHAIN_MISMATCH" in codes(res)


# ---------- Mandate service: replaces_cart_id ----------

def test_replacement_cart_is_signed_and_old_one_abandoned(svc, quotes):
    old = signed_cart(svc)
    quotes.add(quote_id="q_b_2")
    res = svc.create_cart(CartRequest(intent_id=old["intent_id"], merchant_id="store_b", quote_id="q_b_2",
                                      replaces_cart_id=old["id"]))
    assert res.status == "signed" and res.cart["replaces_cart_id"] == old["id"]
    assert svc.status(old["id"]) == "abandoned"


def test_replacement_must_be_same_intent(svc, quotes):
    old = signed_cart(svc)
    other = active_intent(svc)
    res = svc.create_cart(CartRequest(intent_id=other["id"], merchant_id="store_b", quote_id="q_b_7781",
                                      replaces_cart_id=old["id"]))
    assert res.status == "rejected" and res.reasons[0].code == "REPLACED_CART_INVALID"


def test_paid_cart_cannot_be_replaced(svc, quotes):
    old = signed_cart(svc)
    svc._set_status(old["id"], "paid")
    res = svc.create_cart(CartRequest(intent_id=old["intent_id"], merchant_id="store_b", quote_id="q_b_7781",
                                      replaces_cart_id=old["id"]))
    assert res.status == "rejected" and res.reasons[0].code == "REPLACED_CART_PAID"


# ---------- აგენტი: ბლოკი → ახალი შეთავაზება → ask_human → დასტური → გადახდილია ----------

def bump_script(final: str, ids: dict, intent: dict = INTENT) -> list:
    def keep_cart(r):
        ids["old"] = r[0]["cart_id"]
        return [("request_payment", {"cart_id": r[0]["cart_id"]})]

    return [
        [("propose_intent", intent)],
        [("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_b", "sku": BUMP, "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        keep_cart,
        [("create_quote", {"merchant_id": "store_b", "sku": BUMP, "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"], "replaces_cart_id": ids["old"]})],
        lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})],
        final,
    ]


def test_agent_requotes_after_price_change(monkeypatch):
    monkeypatch.setenv("PRICE_BUMP_SKU", BUMP)
    guard, merchants, svc, fw_app = build_system()
    ids: dict = {}
    agent = ShoppingAgent(guard, merchants, llm=FakeLLM(bump_script("გადახდილია.", ids)))
    s = Session()

    async def flow():
        await agent.send(s, "ქურთუკი")
        await agent.approve_intent(s, True)
        assert s.pending and s.pending["kind"] == "payment"
        return await agent.decide_payment(s, True)

    assert asyncio.run(flow()) == "გადახდილია."
    tools = last_tool_outputs(s)
    blocked = tools[4]["output"]
    assert blocked["status"] == "blocked" and "PRICE_CHANGED" in blocked["reason_codes"]
    assert ids["old"] in blocked["note"]
    assert tools[5]["output"]["total"]["amount_minor"] == 24400  # 239 → 244 (B02-ზე მიწოდება უფასოა 200₾-დან)
    new_cart = s.carts[tools[6]["output"]["cart_id"]]
    assert new_cart["replaces_cart_id"] == ids["old"]
    assert svc.status(ids["old"]) == "abandoned"
    assert s.payment and s.payment["status"] == "captured" and s.payment["amount"]["amount_minor"] == 24400
    asked = [d["doc"] for d in fw_app.state.fw.decisions.values() if d["doc"]["verdict"] == "ask_human"]
    assert [r["code"] for r in asked[0]["reasons"]] == ["PRICE_REQUOTED"]


def test_without_bump_env_price_stays(monkeypatch):
    monkeypatch.delenv("PRICE_BUMP_SKU", raising=False)
    from agent.clients import Merchants
    from merchants.server import build_server

    m = Merchants({"store_b": build_server("store_b")})

    async def run():
        q = await m.call("store_b", "create_quote", {"items": [{"sku": BUMP, "quantity": 1}]})
        for _ in range(3):
            got = await m.call("store_b", "get_quote", {"quote_id": q["quote_id"]})
            assert got["total"] == q["total"]
    asyncio.run(run())


# ---------- UI: „ფასი შეიცვალა: 244₾ → 249₾“ ----------

@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "test.db"))


def test_ui_shows_price_change_and_pays(monkeypatch, db):
    monkeypatch.setenv("PRICE_BUMP_SKU", BUMP)
    guard, merchants, _, _ = build_system()
    ids: dict = {}
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = ShoppingAgent(
        guard, merchants, llm=FakeLLM([ASK_ADDRESS] + bump_script("გადახდილია, 244₾.", ids)))
    at.session_state["user"] = auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")
    at.run()
    at.switch_page("pages/agent.py").run()
    at.chat_input[0].set_value("შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250 ₾-მდე").run()
    at.chat_input[0].set_value(ADDRESS).run()
    at.button(key="intent_yes").click().run()
    assert not at.exception and "pay_yes" in keys(at)
    text = page(at)
    assert "ფასი შეიცვალა" in text and "239₾" in text and "244₾" in text
    at.button(key="pay_yes").click().run()
    assert "გადახდილია" in page(at)
