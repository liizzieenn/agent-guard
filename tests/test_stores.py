"""სანდო მაღაზიები: ბაზა (ui/stores.py), აგენტის discover/suggest (agent/loop.py), Mandate service-ის
MERCHANT_UNKNOWN და UI (ბარათი ჩატში, გვერდი „მაღაზიები")."""
import asyncio
from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from agent.clients import ToolError
from agent.loop import Session, ShoppingAgent
from common.errors import ServiceError
from mandate.models import ProposeIntentRequest
from tests.conftest import INTENT_REQ
from tests.test_agent import INTENT, FakeLLM, build_system
from ui import auth, db, stores

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")
PASSWORD = "საიდუმლო-123"


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "test.db"))


@pytest.fixture
def nino() -> auth.User:
    return auth.register("ნინო", "nino@example.ge", PASSWORD)


def ids(user: auth.User) -> dict[str, stores.Store]:
    return {s.id: s for s in stores.for_user(user.id)}


# ---------- ბაზა ----------

@pytest.mark.parametrize("raw, host", [("shop.ge", "shop.ge"), ("https://www.Shop.GE/kids?x=1", "shop.ge"),
                                       ("http://kids-outlet.test:8080/", "kids-outlet.test")])
def test_normalize(raw, host):
    assert stores.normalize(raw) == host


@pytest.mark.parametrize("raw", ["", "shop", "javascript:alert(1)", "ფეხსაცმელი.გე", "a b.ge"])
def test_normalize_rejects(raw):
    with pytest.raises(stores.StoreError):
        stores.normalize(raw)


def test_new_user_trusts_default_stores(nino):
    assert stores.trusted_ids(nino.id) == ["store_a", "store_b", "store_main"]
    store_c = ids(nino)["store_c"]
    assert not store_c.trusted and store_c.status == "active" and store_c.website == "kids-outlet.test"


def test_toggle_is_per_user_and_persists(nino):
    lizi = auth.register("ლიზი", "lizi@example.ge", PASSWORD)
    stores.set_trusted(nino.id, "store_a", False)
    stores.set_trusted(nino.id, "store_c", True)
    assert stores.trusted_ids(nino.id) == ["store_b", "store_c", "store_main"]
    assert stores.trusted_ids(lizi.id) == ["store_a", "store_b", "store_main"]  # სხვას არ ეხება
    with pytest.raises(stores.StoreError):
        stores.set_trusted(nino.id, "usr_unknown", True)


def test_add_known_website_trusts_integrated_store(nino):
    s = stores.add(nino.id, "", "https://www.kids-outlet.test/sale")
    assert s.id == "store_c" and s.trusted and s.status == "active" and not s.mine
    assert stores.trusted_ids(nino.id) == ["store_a", "store_b", "store_c", "store_main"]


def test_add_unknown_website_is_pending_and_private(nino):
    lizi = auth.register("ლიზი", "lizi@example.ge", PASSWORD)
    s = stores.add(nino.id, "ჩემი მაღაზია", "my-shop.test")
    assert s.status == "pending" and s.source == "user" and s.mine and s.trusted
    assert s.id not in stores.trusted_ids(nino.id)  # ინტეგრაციამდე აგენტი იქ ვერ იყიდის
    assert s.id not in ids(lizi)
    with pytest.raises(stores.StoreError):
        stores.set_trusted(lizi.id, s.id, True)
    assert not stores.remove(lizi.id, s.id) and not stores.remove(nino.id, "store_a")
    assert stores.remove(nino.id, s.id) and s.id not in ids(nino)


def test_add_validates_name(nino):
    with pytest.raises(stores.StoreError, match="სახელი"):
        stores.add(nino.id, " ", "new-shop.test")


def test_account_delete_removes_own_stores(nino):
    stores.add(nino.id, "ჩემი მაღაზია", "my-shop.test")
    auth.delete_account(nino.id, PASSWORD)
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM stores WHERE source = 'user'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM user_stores").fetchone()[0] == 0


# ---------- Mandate service ----------

def test_mandate_rejects_unknown_merchant(svc):
    req = {**INTENT_REQ, "constraints": {**INTENT_REQ["constraints"], "allowed_merchants": ["store_b", "usr_x"]}}
    with pytest.raises(ServiceError) as err:
        svc.propose_intent(ProposeIntentRequest.model_validate(req))
    assert err.value.code == "MERCHANT_UNKNOWN"


# ---------- აგენტი ----------

DELIVER_BY = (date.today() + timedelta(days=6)).isoformat()
SUGGEST = ("suggest_store", {"merchant_id": "store_c", "reason_ka": "იქ ქურთუკი ფასდაკლებითაა."})


def agent(script: list) -> ShoppingAgent:
    guard, merchants, _, _ = build_system()
    return ShoppingAgent(guard, merchants, llm=FakeLLM(script))


def run(coro):
    return asyncio.run(coro)


def test_discover_lists_untrusted_and_intent_uses_trusted():
    a = agent([[("discover_stores", {})], "მისამართი?",
               [("propose_intent", {**INTENT, "deliver_by": DELIVER_BY})], "დაადასტურეთ."])
    s = Session(trusted=["store_a", "store_b"])
    run(a.send(s, "ქურთუკი მინდა"))
    found = s.events[0]["output"]
    assert [x["merchant_id"] for x in found["trusted"]] == ["store_a", "store_b"]
    assert found["other"] == [{"merchant_id": "store_c", "name_ka": "კიდს აუთლეტი", "website": "kids-outlet.test",
                                   "payment_methods": ["card_prepaid", "card_on_delivery"]}]
    run(a.send(s, "ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას 12"))
    assert s.intent and s.intent["constraints"]["allowed_merchants"] == ["store_a", "store_b"]


def test_user_adds_suggested_store_then_buys_there():
    # pending-ის tool-ის (suggest_store, propose_intent) შემდეგ ციკლი ჩერდება: შემდეგი ნაბიჯი დასტურის მერეა
    a = agent([[SUGGEST], "კარგი.",
               [("propose_intent", {**INTENT, "deliver_by": DELIVER_BY})],
               [("search_products", {"merchant_id": "store_c", "query_ka": "ქურთუკი", "size": "128"})],
               [("create_quote", {"merchant_id": "store_c", "sku": "C01", "size": "128", "quantity": 1})],
               lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
               lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})], "ნაყიდია."])
    s = Session(trusted=["store_a", "store_b"])
    run(a.send(s, "ქურთუკი მინდა"))
    assert s.pending and s.pending["kind"] == "store" and s.pending["name_ka"] == "კიდს აუთლეტი"
    run(a.decide_store(s, True))
    assert s.trusted == ["store_a", "store_b", "store_c"] and s.pending is None
    run(a.send(s, "მისამართი: ..."))
    assert s.intent and "store_c" in s.intent["constraints"]["allowed_merchants"]
    run(a.approve_intent(s, True))
    assert s.payment and s.payment["status"] == "captured"
    assert next(iter(s.carts.values()))["merchant"]["id"] == "store_c"  # 199 + 6 = 205₾, ბიუჯეტში


def test_declined_store_is_not_allowed_or_suggested_again():
    a = agent([[SUGGEST], "კარგი.", [("discover_stores", {})], "კარგი.",
               [("propose_intent", {**INTENT, "deliver_by": DELIVER_BY})],
               [("search_products", {"merchant_id": "store_c", "query_ka": "ქურთუკი"})], "ვერ."])
    s = Session(trusted=["store_a", "store_b"])
    run(a.send(s, "ქურთუკი მინდა"))
    run(a.decide_store(s, False))
    run(a.send(s, "კიდევ სად შეიძლება?"))
    assert s.trusted == ["store_a", "store_b"]
    assert next(e for e in s.events if e.get("name") == "discover_stores")["output"]["other"] == []
    run(a.send(s, "მისამართი"))
    run(a.approve_intent(s, True))
    search = [e for e in s.events if e.get("name") == "search_products"][-1]
    assert search["error"] and "დაშვებული არ არის" in search["output"]["error"]


def test_agent_cannot_suggest_after_intent_or_trusted_store():
    a = agent([])
    s = Session(trusted=["store_a", "store_b"])
    with pytest.raises(ToolError, match="უკვე სანდოებში"):
        a._suggest_store(s, {"merchant_id": "store_b"})
    s.intent = {"state": {"status": "active"}}
    with pytest.raises(ToolError, match="უკვე დადასტურებულია"):
        a._suggest_store(s, {"merchant_id": "store_c"})


def test_no_trusted_store_no_intent():
    a = agent([])
    with pytest.raises(ToolError, match="სანდო მაღაზია არ აქვს"):
        a._propose_intent(Session(trusted=[]), {**INTENT, "deliver_by": DELIVER_BY})


# ---------- UI ----------

def logged_in(nino: auth.User, script: list) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = agent(script)
    at.session_state["user"] = nino
    at.run()
    return at.switch_page("pages/agent.py").run()


def keys(at: AppTest) -> set:
    return {b.key for b in at.button}


def test_store_card_adds_to_trusted_in_db(nino):
    at = logged_in(nino, [[SUGGEST], "კარგი, მითხარით მისამართი."])
    at.chat_input[0].set_value("ქურთუკი მინდა").run()
    assert "store_yes" in keys(at) and at.chat_input[0].disabled
    text = "\n".join(m.value for m in at.markdown)
    assert "კიდს აუთლეტი" in text and "kids-outlet.test" in text and "ფასდაკლებით" in text
    at.button(key="store_yes").click().run()
    assert not at.exception and "store_yes" not in keys(at)
    assert stores.trusted_ids(nino.id) == ["store_a", "store_b", "store_c", "store_main"]
    assert at.session_state["session"].trusted == ["store_a", "store_b", "store_c", "store_main"]


def test_stores_page_toggle_and_add(nino):
    at = logged_in(nino, [])
    at.switch_page("pages/stores.py").run()
    assert not at.exception
    at.toggle(key="trust_store_a").set_value(False).run()
    assert stores.trusted_ids(nino.id) == ["store_b", "store_main"]
    at.text_input(key="store_name").input("ჩემი მაღაზია")
    at.text_input(key="store_site").input("https://my-shop.test")
    at.button(key="store_add").click().run()
    assert at.success and "ინტეგრაციამდე" in at.success[0].value
    mine = [s for s in stores.for_user(nino.id) if s.mine]
    assert len(mine) == 1 and f"drop_{mine[0].id}" in keys(at)
    at.text_input(key="store_site").input("ცუდი მისამართი")
    at.button(key="store_add").click().run()
    assert at.error and "არასწორია" in at.error[0].value


def test_remove_from_list_is_personal_reversible_and_separate_from_trust(nino):
    lizi = auth.register("ლიზი", "lizi@example.ge", PASSWORD)
    assert stores.remove_from_list(nino.id, "store_a")
    assert "store_a" not in ids(nino) and "store_a" not in stores.trusted_ids(nino.id)
    assert "store_a" in stores.trusted_ids(lizi.id)
    assert stores.removed_ids(nino.id) == {"store_a"}
    assert not stores.restore_to_list(lizi.id, "store_a")
    assert stores.restore_to_list(nino.id, "store_a") and "store_a" in stores.trusted_ids(nino.id)
    stores.set_trusted(nino.id, "store_a", False)
    assert stores.remove_from_list(nino.id, "store_a") and stores.restore_to_list(nino.id, "store_a")
    assert "store_a" in ids(nino) and "store_a" not in stores.trusted_ids(nino.id)


def test_only_jury_checkout_store_cannot_be_removed(nino, monkeypatch):
    assert stores.remove_from_list(nino.id, "store_main")
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    assert "store_main" in ids(nino)
    assert not stores.remove_from_list(nino.id, "store_main")
    assert stores.remove_from_list(nino.id, "store_b")
    assert stores.removed_ids(nino.id) == {"store_b"}


def test_stores_page_remove_and_restore(nino):
    at = logged_in(nino, [])
    at.switch_page("pages/stores.py").run()
    at.button(key="drop_store_a").click().run()
    assert not at.exception
    assert "trust_store_a" not in {t.key for t in at.toggle}
    assert "restore_store_a" in keys(at)
    assert "store_a" not in stores.trusted_ids(nino.id)
    at.button(key="restore_store_a").click().run()
    assert not at.exception and at.toggle(key="trust_store_a").value
    assert "restore_store_a" not in keys(at)
