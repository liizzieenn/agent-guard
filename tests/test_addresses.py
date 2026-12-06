"""მისამართები: ბაზა (ui/addresses.py), აგენტის offer_saved_address / choose_address / change_address
(agent/loop.py) და UI (ბარათი ჩატში, „მისამართის შეცვლა", „ჩემი მისამართები")."""
import asyncio
from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from agent.clients import ToolError
from agent.loop import Session, ShoppingAgent
from tests.test_agent import INTENT, INTENT_TIGHT, FakeLLM, build_system
from ui import addresses, auth

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")
DELIVER_BY = (date.today() + timedelta(days=6)).isoformat()
HOME = {"recipient_ka": "ნინო ბერიძე", "phone": "599 12 34 56", "city": "თბილისი",
        "address_ka": "ვაჟა-ფშაველას გამზ. 12, ბინა 5"}
WORK = {"recipient_ka": "ნინო ბერიძე", "phone": "599123456", "city": "ბათუმი", "address_ka": "რუსთაველის 7"}
NO_ADDRESS = {k: v for k, v in INTENT.items() if k not in HOME}  # მიზანი მისამართის ველების გარეშე


def ship_to(intent: dict) -> dict:
    """მანდატის ship_to ცარიელი ველების გარეშე (note_ka: None)."""
    return {k: v for k, v in intent["ship_to"].items() if v is not None}


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "test.db"))


@pytest.fixture
def nino() -> auth.User:
    return auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")


# ---------- ბაზა ----------

def test_remember_dedupes_and_orders_by_last_use(nino):
    home = addresses.remember(nino.id, HOME)
    addresses.remember(nino.id, WORK)
    again = addresses.remember(nino.id, {**HOME, "phone": "599-12-34-56", "address_ka": " ვაჟა-ფშაველას  გამზ. 12, ბინა 5"})
    assert again.id == home.id  # იგივე მისამართი სხვა ფორმატით
    assert [a.city for a in addresses.for_user(nino.id)] == ["თბილისი", "ბათუმი"]


@pytest.mark.parametrize("change, error", [({"city": " "}, "ქალაქი"), ({"phone": "599 12"}, "ტელეფონის")])
def test_clean_validates(change, error):
    with pytest.raises(addresses.AddressError, match=error):
        addresses.clean({**HOME, **change})


def test_update_and_delete_only_own(nino):
    lizi = auth.register("ლიზი", "lizi@example.ge", "საიდუმლო-123")
    a = addresses.remember(nino.id, HOME)
    with pytest.raises(addresses.AddressError):
        addresses.update(lizi.id, a.id, WORK)
    assert not addresses.delete(lizi.id, a.id)
    addresses.update(nino.id, a.id, {**HOME, "address_ka": "ჭავჭავაძის 1"})
    assert addresses.for_user(nino.id)[0].address_ka == "ჭავჭავაძის 1"
    assert addresses.for_user(lizi.id) == []
    assert addresses.delete(nino.id, a.id) and addresses.for_user(nino.id) == []


# ---------- აგენტი ----------

def agent(script: list) -> ShoppingAgent:
    guard, merchants, _, _ = build_system()
    return ShoppingAgent(guard, merchants, llm=FakeLLM(script))


def run(coro):
    return asyncio.run(coro)


def saved(*ship_tos: dict) -> list[dict]:
    return [{"address_id": f"adr_{i}", **a} for i, a in enumerate(ship_tos)]


def test_saved_address_goes_from_db_not_from_llm():
    # LLM-მა ცდილობს სხვა მისამართის ჩაწერას use_saved_address-თან ერთად: მიზანში მაინც არჩეული იწერება
    a = agent([[("offer_saved_address", {})],
               [("propose_intent", {**INTENT, "city": "ქუთაისი", "use_saved_address": True, "deliver_by": DELIVER_BY})]])
    s = Session(saved_addresses=saved(HOME, WORK))
    run(a.send(s, "ქურთუკი მინდა"))
    assert s.pending and s.pending["kind"] == "address" and len(s.pending["options"]) == 2
    run(a.choose_address(s, "adr_1"))
    assert s.intent and ship_to(s.intent) == WORK
    assert any(e["kind"] == "address_reused" for e in s.events)


def test_other_address_asks_user():
    a = agent([[("offer_saved_address", {})], "კარგი, მითხარით ახალი მისამართი."])
    s = Session(saved_addresses=saved(HOME))
    run(a.send(s, "ქურთუკი მინდა"))
    assert run(a.choose_address(s, None)) == "კარგი, მითხარით ახალი მისამართი."
    assert s.chosen_address is None and "სხვა მისამართი სურს" in s.messages[-2]["content"]


def test_offer_and_saved_flag_need_saved_address():
    a = agent([])
    with pytest.raises(ToolError, match="შენახული მისამართი არ არის"):
        a._offer_address(Session())
    with pytest.raises(ToolError, match="არ აურჩევია"):
        a._propose_intent(Session(), {**NO_ADDRESS, "use_saved_address": True})


def test_change_address_revokes_and_needs_new_approval():
    a = agent([[("propose_intent", {**INTENT, "deliver_by": DELIVER_BY})], "ვეძებ.", "კარგი, ვაგრძელებ."])
    s = Session()
    run(a.send(s, "ქურთუკი, ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას 12"))
    run(a.approve_intent(s, True))
    old = s.require_intent()
    assert s.intent_status == "active" and s.pending is None

    reply = run(a.change_address(s, WORK))
    assert "მისამართი შევცვალე" in reply
    assert a.guard.get_mandate(old["id"])["state"]["status"] == "revoked"
    new = s.require_intent()
    assert s.pending and s.pending["kind"] == "intent" and new["id"] != old["id"]
    assert ship_to(new) == WORK and new["constraints"] == old["constraints"]
    assert new["trace_id"] == old["trace_id"]

    run(a.approve_intent(s, True))  # ახალი დასტური; LLM ცვლილების შესახებ შეტყობინებას იღებს
    assert s.intent_status == "active"
    note = next(m["content"] for m in reversed(s.messages) if m["role"] == "user" and isinstance(m["content"], str))
    assert "მისამართი შეცვალა" in note and "ბათუმი" in note


def test_no_change_after_payment():
    s = Session(intent={"id": "im_x", "state": {"status": "consumed"}}, payment={"status": "captured"})
    with pytest.raises(ToolError, match="გადახდის შემდეგ"):
        run(agent([]).change_address(s, WORK))


# ---------- UI ----------

def logged_in(user: auth.User, script: list) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = agent(script)
    at.session_state["user"] = user
    at.run()
    return at.switch_page("pages/agent.py").run()


def keys(at: AppTest) -> set:
    return {b.key for b in at.button}


def text(at: AppTest) -> str:
    return "\n".join(m.value for m in at.markdown if not m.value.startswith("<style>"))


def test_confirmed_address_is_saved_then_offered(nino):
    at = logged_in(nino, [[("propose_intent", {**INTENT, "deliver_by": DELIVER_BY})], "ვეძებ."])
    at.chat_input[0].set_value("ქურთუკი, ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას გამზ. 12, ბინა 5").run()
    at.button(key="intent_yes").click().run()
    assert [a.city for a in addresses.for_user(nino.id)] == ["თბილისი"]  # დადასტურებისას შეინახა

    again = logged_in(nino, [[("offer_saved_address", {})],
                             [("propose_intent", {**NO_ADDRESS, "use_saved_address": True, "deliver_by": DELIVER_BY})]])
    again.chat_input[0].set_value("კიდევ ერთი ქურთუკი მინდა").run()
    assert "addr_yes" in keys(again) and "ვაჟა-ფშაველას გამზ. 12" in text(again)
    again.button(key="addr_yes").click().run()
    assert not again.exception and "intent_yes" in keys(again)
    assert again.session_state["session"].intent["ship_to"]["address_ka"] == HOME["address_ka"]


def test_change_address_panel_creates_new_intent(nino):
    at = logged_in(nino, [[("propose_intent", {**INTENT, "deliver_by": DELIVER_BY})], "ვეძებ."])
    at.chat_input[0].set_value("ქურთუკი, ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას 12").run()
    at.button(key="intent_yes").click().run()
    assert "change_submit" in keys(at)
    old_id = at.session_state["session"].intent["id"]

    at.radio(key="change_pick").set_value("ახალი მისამართი")
    at.text_input(key="change_recipient").input("ნინო ბერიძე")
    at.text_input(key="change_phone").input("599 12 34 56")
    at.text_input(key="change_city").input("ბათუმი")
    at.text_input(key="change_street").input("რუსთაველის 7")
    at.button(key="change_submit").click().run()
    assert not at.exception and not at.error
    s = at.session_state["session"]
    assert s.intent["id"] != old_id and s.intent["ship_to"]["city"] == "ბათუმი"
    assert "intent_yes" in keys(at)  # ჯერ ახალი დასტური (მისამართი კიდევ შეიძლება შეიცვალოს)
    assert "მისამართი შევცვალე" in at.chat_message[-1].markdown[0].value


def test_change_panel_rejects_incomplete_address(nino):
    at = logged_in(nino, [[("propose_intent", {**INTENT, "deliver_by": DELIVER_BY})], "ვეძებ."])
    at.chat_input[0].set_value("ქურთუკი, ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას 12").run()
    at.button(key="intent_yes").click().run()
    at.radio(key="change_pick").set_value("ახალი მისამართი")
    at.text_input(key="change_city").input("ბათუმი")
    at.button(key="change_submit").click().run()
    assert at.error and "შეავსეთ" in at.error[0].value


def test_delivery_page_edits_and_deletes_address(nino):
    a = addresses.remember(nino.id, HOME)
    at = logged_in(nino, [])
    at.switch_page("pages/delivery_addresses.py").run()
    assert not at.exception and "ვაჟა-ფშაველას" in text(at)
    at.text_input(key=f"aa_{a.id}").input("ჭავჭავაძის 1")
    at.button(key=f"asave_{a.id}").click().run()
    assert addresses.for_user(nino.id)[0].address_ka == "ჭავჭავაძის 1"
    at.button(key=f"adel_{a.id}").click().run()
    assert addresses.for_user(nino.id) == []


def test_can_add_address_before_first_order_and_offer_it_in_chat(nino):
    at = logged_in(nino, [[("offer_saved_address", {})], "რომელ მისამართზე მოგიტანოთ?"])
    at.switch_page("pages/account.py").run()
    assert any(link.label == "ჩემი მისამართები" for link in at.page_link)
    # AppTest direct page switching bypasses the app router that sets this flag.
    at.session_state["in_account_settings"] = True
    at.switch_page("pages/delivery_addresses.py").run()
    assert any(link.label == "ანგარიშზე დაბრუნება" for link in at.page_link)
    at.button(key="asave_new").click().run()
    assert at.error and addresses.for_user(nino.id) == []
    for key, field in {"ar": "recipient_ka", "ap": "phone", "ac": "city", "aa": "address_ka"}.items():
        at.text_input(key=f"{key}_new").input(HOME[field])
    at.button(key="asave_new").click().run()
    assert not at.exception
    [saved] = addresses.for_user(nino.id)
    assert saved.ship_to() == HOME
    assert not at.session_state["session"].intent
    at.switch_page("pages/agent.py").run()
    at.chat_input[0].set_value("მინდა მიტანის მისამართი ავირჩიო").run()
    assert at.session_state["session"].pending["options"][0]["address_id"] == saved.id


def test_change_before_first_approval_replaces_pending_intent():
    a = agent([[("propose_intent", {**INTENT, "deliver_by": DELIVER_BY})]])
    s = Session()
    run(a.send(s, "ქურთუკი"))
    old = s.require_intent()
    run(a.change_address(s, WORK))
    assert a.guard.get_mandate(old["id"])["state"]["status"] == "revoked"
    assert s.pending and s.pending["kind"] == "intent" and ship_to(s.require_intent()) == WORK


def test_change_while_payment_waits_abandons_cart():
    """230₾ ბიუჯეტი, 244₾ ქურთუკი → გადახდა დასტურს ელოდება → მისამართის შეცვლა: კალათა უქმდება."""
    a = agent([[("propose_intent", {**INTENT_TIGHT, "deliver_by": DELIVER_BY})],
               [("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
               [("create_quote", {"merchant_id": "store_b", "sku": "B02", "size": "128", "quantity": 1})],
               lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
               lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})]])
    s = Session()
    run(a.send(s, "ქურთუკი"))
    run(a.approve_intent(s, True))
    assert s.pending and s.pending["kind"] == "payment"
    [cart_id] = list(s.carts)
    run(a.change_address(s, WORK))
    assert a.guard.get_mandate(cart_id)["state"]["status"] == "abandoned"
    assert s.carts == {} and s.pending and s.pending["kind"] == "intent"
    assert any(e["kind"] == "payment_abandoned" for e in s.events)


def test_store_question_blocks_address_change():
    s = Session(intent={"id": "im_x", "state": {"status": "pending_user"}}, pending={"kind": "store"})
    with pytest.raises(ToolError, match="ღია შეკითხვას"):
        run(agent([]).change_address(s, WORK))


def test_optional_pin_link_is_bounded_and_only_contains_coordinates():
    from ui.components.location_pin import pin_url

    assert pin_url({"lat": 41.7151, "lng": 44.8271}).endswith("#map=18/41.71510/44.82710")
    assert not pin_url({"lat": 91, "lng": 44})
    assert not pin_url({"lat": 41, "lng": float("nan")})
    assert not pin_url({"lat": "41", "lng": 44})
