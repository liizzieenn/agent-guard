"""UI-ის ტესტი Streamlit-ის AppTest-ით: რეალური აგენტი და v0.2 სერვისები (in-process), ყალბი LLM.
ღილაკებს ვაჭერთ ისე, როგორც ადამიანი: მაგალითი → აგენტი მისამართს კითხულობს → პასუხი ჩატში →
„ვადასტურებ" → „გადახდა 239₾"."""
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from agent.loop import Session, ShoppingAgent
from tests.test_agent import INTENT, INTENT_TIGHT, FakeLLM, build_system
from ui import auth, history, personal_data
from ui.components.mandate import verdict
from ui.format import address, day, deadline, gel, tbilisi_time
from ui.timeline import lines

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")
ASK_ADDRESS = "სად მოგიტანოთ? მითხარით მიმღების სახელი, ტელეფონი და მისამართი."
ADDRESS = "ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას გამზ. 12, ბინა 5"
# ვადა დღეიდან 6 დღეში: მაღაზიის მიწოდება (3 დღე) ყოველთვის ეტევა, ტესტი თარიღზე არ არის მიბმული
DELIVER_BY = (date.today() + timedelta(days=6)).isoformat()


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    """ყოველ ტესტს თავისი ცარიელი ბაზა: ნამდვილ data/agent_guard.db-ს არ ვეხებით."""
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "test.db"))


def script(final: str, intent: dict) -> list:
    return [
        ASK_ADDRESS,  # მაგალითში მისამართი არ წერია: აგენტი ჯერ კითხულობს
        [("propose_intent", {**intent, "deliver_by": DELIVER_BY})],
        [("search_products", {"merchant_id": "store_a", "query_ka": "ქურთუკი", "size": "128"}),
         ("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_b", "sku": "B02", "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})],
        final,
    ]


def app_with(final: str, intent: dict = INTENT, user: auth.User | None = None) -> AppTest:
    """INTENT (250₾) → Firewall: allow. INTENT_TIGHT (230₾) → 239₾ 4%-ით აჭარბებს → ask_human.
    მომხმარებელი უკვე შესულია (ნინო, ან გადაცემული user)."""
    guard, merchants, _, _ = build_system()
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = ShoppingAgent(guard, merchants, llm=FakeLLM(script(final, intent)))
    at.session_state["user"] = user or auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")
    at.run()
    return at.switch_page("pages/agent.py").run()


def uid(at: AppTest) -> str:
    return at.session_state["user"].id


def start(at: AppTest) -> AppTest:
    """მაგალითი → აგენტის შეკითხვა → მისამართი ჩატში → მიზნის ბარათი."""
    at.chat_input[0].set_value("შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250 ₾-მდე").run()
    at.chat_input[0].set_value(ADDRESS).run()
    return at


def page(at: AppTest) -> str:
    """გვერდის ტექსტი (markdown + caption), CSS-ის <style> ბლოკის გარეშე."""
    texts = [m.value for m in at.markdown if not m.value.startswith("<style>")]
    return "\n".join(texts) + "\n" + "\n".join(m.value for m in at.caption)


def keys(at: AppTest) -> set:
    return {b.key for b in at.button}


def test_start_page():
    at = app_with("x")
    assert not at.exception
    assert "example" in keys(at)
    assert "ag-sc-n" not in page(at)
    assert "დაწერეთ ჩვეულებრივ ქართულად" not in page(at)
    assert "რა გინდათ იყიდოთ?" in page(at) and {"demo_shop", "demo_food", "demo_subscription"} <= keys(at)
    assert all(at.button(key=key).proto.type == "primary"
               for key in ("demo_shop", "demo_food", "demo_subscription"))


def test_typed_thermos_asks_first_then_shows_offers(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    at = app_with("unused")
    searched = []

    async def catalog(mid, tool, params):
        searched.append((mid, tool, params))
        return [{"sku": "MS-3", "title_ka": "ტერმოსი 0.5 ლ", "price": {"currency": "GEL", "amount_minor": 3500}}]

    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    next_steps = FakeLLM([[("search_products", {"merchant_id": "store_main", "query_ka": "თერმოსი",
                                                 "max_price_gel": 50})], "ვიპოვე 0.5 ლ თერმოსი, 35 ₾."])
    at.session_state["agent"] = ShoppingAgent(guard, SimpleNamespace(ids=["store_main"], call=catalog), llm=next_steps)
    at.chat_input[0].set_value("თერმოსის ყიდვა მინდა").run()
    reply = at.chat_message[-1].markdown[0].value
    assert "მოცულობის" in reply and "ბიუჯეტში" in reply and "მისამართ" not in reply
    assert not searched
    at.chat_input[0].set_value("ნახევარი ლიტრი მინდა, 50 ლარამდე").run()
    assert "35 ₾" in at.chat_message[-1].markdown[0].value
    assert searched == [("store_main", "search_products", {"query_ka": "თერმოსი ტერმოსი", "size": None,
                                                              "max_price_minor": 5000})]
    guard.propose_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_quick_thermos_search_uses_real_catalog_read_path_only(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    at = app_with("unused")
    checked = []

    async def catalog(mid, tool, args):
        checked.append(mid)
        assert tool == "search_products"
        assert args["query_ka"] == ("თერმოსი ტერმოსი" if mid == "store_main" else "თერმოსი")
        if mid != "store_main":
            return []
        return [{"sku": "MS-1", "title_ka": "ფოლადის ტერმოსი", "price": {"currency": "GEL", "amount_minor": 3500}}]

    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    model = Mock(side_effect=AssertionError("Quick preview must not call the model"))
    at.session_state["agent"] = ShoppingAgent(
        guard, SimpleNamespace(ids=["store_main", "store_a", "store_b", "store_c"], call=catalog), llm=model)
    at.button(key="example").click().run()
    assert not at.exception
    assert "ფოლადის ტერმოსი" in at.chat_message[-1].markdown[0].value
    assert "35 ₾" in at.chat_message[-1].markdown[0].value
    assert set(checked) == {"store_main", "store_a", "store_b"}
    assert at.session_state["session"].intent is None and not at.chat_input[0].disabled
    guard.propose_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_quick_offer_opens_store_login_only_after_selection(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    at = app_with("unused")
    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    row = {"sku": "MS-3", "title_ka": "თერმოსი", "price": {"currency": "GEL", "amount_minor": 3500}}

    async def catalog(mid, tool, args):
        return row if tool == "get_product" else [row]

    at.session_state["agent"] = ShoppingAgent(
        guard, SimpleNamespace(ids=["store_main"], call=catalog), llm=Mock())
    at.button(key="example").click().run()
    assert "store_connect_current" not in keys(at)
    at.button(key="choose_offer_store_main_MS-3").click().run()
    assert not at.exception and "store_connect_current" in keys(at)
    assert at.session_state["session"].pending["kind"] == "store_connection"
    assert not any("პაროლი" in field.label for field in at.text_input)
    s = history.load_session(history.dump_session(at.session_state["session"]))
    assert s.pending["sku"] == "MS-3"
    at.button(key="store_connect_cancel").click().run()
    assert not at.exception and at.session_state["session"].pending is None
    guard.propose_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_thermos_discussion_does_not_repeat_selection_or_question(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    at = app_with("unused")
    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    row = {"sku": "MS-3", "title_ka": "თერმოსი", "images": [],
           "price": {"currency": "GEL", "amount_minor": 3500}}
    calls = []

    async def catalog(mid, tool, args):
        assert mid == "store_main"
        calls.append(tool)
        return row if tool == "get_product" else [row]

    model = Mock(wraps=FakeLLM([
        [("get_product", {"merchant_id": "store_main", "sku": "MS-3"})],
        "თერმოსი 35 ₾ ღირს.",
    ]))
    at.session_state["agent"] = ShoppingAgent(
        guard, SimpleNamespace(ids=["store_main"], call=catalog), llm=model, checkout_forms=True)
    offer = "choose_offer_store_main_MS-3"
    at.chat_input[0].set_value("თერმოსის ყიდვა მინდა").run()
    at.chat_input[0].set_value("მოცულობას მნიშვნელობა არ აქვს. ბიუჯეტი ჯერ არ დამიდგენია.").run()
    at.button(key=offer).click().run()
    assert not at.exception and not at.error
    assert "ნივთი მონიშნულია" in at.chat_message[-1].markdown[0].value
    assert "რისი დაზუსტება" not in page(at)
    assert offer not in keys(at)
    assert at.session_state["session"].pending is None
    at.chat_input[0].set_value("არაფერი").run()
    assert at.chat_message[-1].markdown[0].value == "გასაგებია, ამ ნივთზე აღარ გავაგრძელებ."
    assert offer not in keys(at)
    assert calls == ["search_products", "get_product"]
    model.assert_not_called()

    saved = history.get_chat(uid(at), at.session_state["chat_id"]).session
    assert saved.selected_offer == ("store_main", "MS-3")
    at.chat_input[0].set_value("რა ღირს ეს თერმოსი?").run()
    assert not at.exception and not at.error
    assert "35 ₾" in at.chat_message[-1].markdown[0].value
    assert offer not in keys(at)
    guard.propose_intent.assert_not_called()
    guard.pay.assert_not_called()


def test_legacy_offer_question_accepts_nothing_without_model_call():
    import asyncio

    model = Mock(side_effect=AssertionError("No follow-up question to answer"))
    agent = ShoppingAgent(Mock(), SimpleNamespace(ids=["store_main"]), llm=model)
    s = Session(messages=[{"role": "assistant", "content":
                            "ვარიანტი მონიშნულია. რისი დაზუსტება გსურთ ამ ნივთზე?"}])
    assert asyncio.run(agent.send(s, "არაფერი.")) == "გასაგებია, ამ ნივთზე აღარ გავაგრძელებ."
    assert s.pending is None and not s.recommendations
    model.assert_not_called()


def test_full_flow_with_ask_human():
    at = app_with("გადახდა დასრულდა, ქურთუკი 9 დეკემბერს მოვა.", INTENT_TIGHT)
    at.chat_input[0].set_value("შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250 ₾-მდე").run()
    # მისამართის გარეშე ყიდვა არ იწყება: აგენტი კითხულობს, ჩატი ღიაა, ბარათი ჯერ არ არის
    assert at.chat_message[-1].markdown[0].value == ASK_ADDRESS
    assert not at.chat_input[0].disabled and "intent_yes" not in keys(at)

    at.chat_input[0].set_value(ADDRESS).run()
    # Intent-ის ბარათი: ბიუჯეტი, hold, ვადა თბილისის დროით, მისამართი; ჩატი დაკეტილია დასტურამდე
    text = page(at)
    assert "დაადასტურეთ მიზანი და მისამართი" in text and "230₾" in text and "276₾" in text
    assert deadline(f"{DELIVER_BY}T20:00:00Z") in text
    assert "ნინო ბერიძე · 599 12 34 56" in text and "თბილისი, ვაჟა-ფშაველას გამზ. 12, ბინა 5" in text
    assert at.chat_input[0].disabled

    at.button(key="intent_yes").click().run()
    assert "pay_yes" in keys(at)
    text = page(at)
    assert "დაადასტურეთ 239₾ გადახდა?" in text  # Firewall-ის OVER_BUDGET წესი
    assert "+9₾ (4%)" in text  # ბიუჯეტის გადაჭარბება ბარათზე
    assert "276₾" not in text  # ტექნიკური hold-ის ანგარიში ჩვეულებრივ ჩატში აღარ ჩანს.
    assert not [e.label for e in at.expander if e.label.startswith("Firewall-მა დაბლოკა")]
    at.button(key="open_agent_audit").click().run()
    assert [e.label for e in at.expander if e.label.startswith("Firewall-მა დაბლოკა")]  # ნამდვილი დეტექტორი
    assert "რა ეწერა პროდუქტის ტექსტში" in page(at)
    assert "ბარათზე დაიბლოკა" in page(at) and "276₾" in page(at)

    at.button(key="pay_yes").click().run()
    assert not at.exception and not at.error
    text = page(at)
    assert "გადახდილია" in text and "239₾" in text and "ord_" in text and "ნინო ბერიძე" in text
    assert at.chat_message[-1].markdown[0].value.startswith("გადახდა დასრულდა")
    at.button(key="open_agent_audit").click().run()
    assert "შესრულდა" in page(at)  # მიზნის სტატუსი: consumed


def test_user_rejects_payment():
    at = app_with("კარგი, არ ვიყიდი.", INTENT_TIGHT)
    start(at)
    at.button(key="intent_yes").click().run()
    at.button(key="pay_no").click().run()
    assert "გადახდილია" not in page(at)
    at.button(key="open_agent_audit").click().run()
    assert "თქვენ უარყავით გადახდა" in page(at)


def test_direct_allow_needs_no_payment_card():
    at = app_with("ნაყიდია.")
    start(at)
    at.button(key="intent_yes").click().run()
    assert "pay_yes" not in keys(at)
    assert "გადახდილია" in page(at)


def test_intent_rejected_keeps_chat_open():
    at = app_with("კარგი, მითხარით სხვა რამე.")
    start(at)
    at.button(key="intent_no").click().run()
    assert not at.chat_input[0].disabled
    at.button(key="open_agent_audit").click().run()
    assert "თქვენ მიზანი არ დაადასტურეთ" in page(at)


def test_firewall_blocks_grouped_once_without_disabling_chat():
    at = app_with("unused")
    at.chat_input[0].set_value("შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250 ₾-მდე").run()
    session = at.session_state["session"]
    for sku in ("QA1", "QA2", "QA1"):
        session.log("firewall_blocked", merchant_id="store_a", sku=sku, explanation_ka="სატესტო გამაფრთხილებელი ტექსტი")
    at.run()
    assert "LIVE" not in page(at)
    assert not [e for e in at.expander if e.label.startswith("Firewall-მა დაბლოკა")]
    at.button(key="open_agent_audit").click().run()
    group = [e for e in at.expander if e.label.startswith("Firewall-მა დაბლოკა")]
    assert [e.label for e in group] == ["Firewall-მა დაბლოკა 2 პროდუქტი"]
    assert "LIVE" in page(at)
    assert not at.exception and not at.chat_input[0].disabled
    assert at.chat_message[-1].markdown[0].value == ASK_ADDRESS


def test_new_conversation_resets():
    at = app_with("ნაყიდია.")
    at.chat_input[0].set_value("შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250 ₾-მდე").run()
    at.button(key="new_chat").click().run()
    assert "example" in keys(at) and not at.chat_message


def test_new_conversation_survives_reload_and_does_not_create_history_row(monkeypatch):
    from ui import state

    at = app_with("ნაყიდია.")
    at.chat_input[0].set_value("შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250 ₾-მდე").run()
    uid_ = uid(at)
    old_chat = at.session_state["chat_id"]
    at.button(key="new_chat").click().run()
    new_chat = at.session_state["chat_id"]
    assert new_chat != old_chat
    assert [r.id for r in history.list_chats(uid_)] == [old_chat]

    token = auth.start_session(uid_)
    monkeypatch.setattr(state, "_cookie_token", lambda: token)
    refreshed = AppTest.from_file(APP, default_timeout=60)
    refreshed.session_state["agent"] = at.session_state["agent"]
    refreshed.run()
    refreshed.switch_page("pages/agent.py").run()
    assert not refreshed.exception
    assert refreshed.session_state["chat_id"] == new_chat
    assert not refreshed.chat_message and "example" in keys(refreshed)
    assert f"chat_{old_chat}" in keys(refreshed)


def test_empty_catalog_answer_is_visible_in_chat(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    at = app_with("unused")

    async def no_products(*args):
        return []

    args = {"merchant_id": "store_main", "query_ka": "კაპუჩინო"}
    at.session_state["agent"] = ShoppingAgent(
        Mock(), SimpleNamespace(ids=["store_main"], call=no_products),
        llm=FakeLLM([[("search_products", args)], " "]),
    )
    at.chat_input[0].set_value("კაპუჩინო მინდა").run()
    assert not at.exception
    assert "ვერ ვიპოვე" in at.chat_message[-1].markdown[0].value
    assert len(at.chat_message) == 2


# ---------- ისტორია და მანდატები (SQLite) ----------

def paid_chat() -> AppTest:
    """სრული ყიდვა (allow) → საუბარი და მანდატები ბაზაშია."""
    at = app_with("ნაყიდია.")
    start(at)
    at.button(key="intent_yes").click().run()
    assert "გადახდილია" in page(at)
    return at


def test_history_saves_and_reopens_chat():
    at = paid_chat()
    chat_id = at.session_state["chat_id"]
    [row] = history.list_chats(uid(at))
    assert row.id == chat_id and row.status == "paid" and row.title.startswith("შვილს ზამთრის ქურთუკი")

    at.button(key="new_chat").click().run()  # ახალი საუბარი: ძველი სიაში რჩება
    assert not at.chat_message and f"chat_{chat_id}" in keys(at)

    at.button(key=f"chat_{chat_id}").click().run()  # ძველის გახსნა: მხოლოდ სანახავად
    text = page(at)
    assert "შენახული საუბარი" in text and "გადახდილია" in text and "ord_" in text
    assert at.chat_message[-1].markdown[0].value == "ნაყიდია."
    assert not at.chat_input and "intent_yes" not in keys(at)

    at.button(key="back_live").click().run()
    assert "example" in keys(at) and "შენახული საუბარი" not in page(at)


def test_sidebar_deletes_only_selected_chat_after_confirmation():
    at = app_with("unused")
    at.chat_input[0].set_value("შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250 ₾-მდე").run()
    active = at.session_state["chat_id"]
    old = history.new_id()
    history.save(uid(at), old, [("user", "სხვა საუბარი")], Session(user_id=uid(at)))
    at.run()

    at.button(key=f"chat_trash_{old}").click().run()
    assert history.get_chat(uid(at), old) is not None
    at.button(key=f"chat_keep_{old}").click().run()
    assert f"chat_confirm_delete_{old}" not in keys(at)
    assert history.get_chat(uid(at), old) is not None

    at.button(key=f"chat_{old}").click().run()
    at.button(key=f"chat_trash_{old}").click().run()
    at.button(key=f"chat_confirm_delete_{old}").click().run()
    assert not at.exception
    assert at.session_state["view"] is None
    assert [row.id for row in history.list_chats(uid(at))] == [active]

    at.button(key=f"chat_trash_{active}").click().run()
    at.button(key=f"chat_confirm_delete_{active}").click().run()
    assert not at.exception
    assert history.list_chats(uid(at)) == []
    assert history.active_chat_id(uid(at)) == at.session_state["chat_id"] != active
    assert not at.chat_message and "example" in keys(at)


def test_mandates_page_lists_confirmed_and_verifies():
    at = paid_chat()
    at.switch_page("pages/mandates.py").run()
    assert not at.exception
    text = page(at)
    assert "ჩემი მანდატები" in text and "ხელმოწერა შემოწმებულია" in text
    assert "250₾" in text and "239₾" in text and "ბავშვთა სამყარო" in text and "ნინო ბერიძე" in text

    [rec] = history.confirmed_mandates(uid(at))
    assert rec.intent["approved_by"] and rec.carts and (rec.payment or {}).get("status") == "captured"
    at.button(key=f"open_{rec.chat_id}_0").click().run()  # „საუბრის გახსნა" → „აგენტი"
    assert "example" not in keys(at) and at.chat_message


def test_unconfirmed_intent_is_not_a_mandate():
    at = app_with("კარგი.")
    start(at)  # მიზანი შედგა, მაგრამ არ დაგვიდასტურებია
    assert history.list_chats(uid(at))[0].status == "waiting"
    assert history.confirmed_mandates(uid(at)) == []
    at.switch_page("pages/mandates.py").run()
    assert "ჯერ დადასტურებული მანდატი არ გაქვთ" in page(at)


@pytest.mark.parametrize("path, title", [("pages/security.py", "უსაფრთხოება"), ("pages/about.py", "ჩვენ შესახებ")])
def test_static_pages(path, title):
    at = app_with("x")
    at.switch_page(path).run()
    assert not at.exception and title in page(at)
    assert "new_chat" not in keys(at)
    if path.endswith("about.py"):
        assert any(link.label == "მთავარ გვერდზე დაბრუნება" for link in at.page_link)


def test_session_roundtrip_and_status():
    s = Session(trace_id="tr_1", products={("store_a", "A01"): {"title_ka": "ქურთუკი"}}, blocked={("store_a", "A01")},
                events=[{"kind": "intent_rejected"}])
    back = history.load_session(history.dump_session(s))
    assert back.products == s.products and back.blocked == s.blocked and back.trace_id == "tr_1"
    assert history.chat_status(back) == "cancelled"
    assert history.title_of([("user", "  ძალიან   " + "გრძელი " * 20)]).endswith("…")


def test_verdict_labels():
    assert verdict(None) == ("შემოწმება ვერ მოხერხდა", "info")
    assert verdict({"valid": True, "reasons": []})[1] == "ok"
    assert verdict({"valid": False, "reasons": [{"code": "MANDATE_SIGNATURE_INVALID"}]})[1] == "block"
    assert verdict({"valid": False, "reasons": [{"code": "MANDATE_UNKNOWN"}]}) == ("ხელმოწერა სწორია · არქივი", "ok")


# ---------- ფორმატირება და ჟურნალი ----------

def test_format_helpers():
    assert gel({"amount_minor": 26500}) == "265₾" and gel(24450) == "244.50₾" and gel(None) == "—"
    assert deadline("2026-12-11T20:00:00Z") == "11 დეკ (პარასკევი) ბოლომდე"
    assert tbilisi_time("2026-12-05T12:06:01Z") == "5 დეკ, 16:06"
    assert day("2026-12-07T20:00:00Z") == "7 დეკ" and day("2026-12-07T10:00:00Z") == "7 დეკ"
    assert address({"recipient_ka": "ნინო", "phone": "599 12 34 56", "city": "ბათუმი", "address_ka": "გორგასლის 3",
                    "note_ka": "მე-2 სადარბაზო"}) == ("ნინო · 599 12 34 56", "ბათუმი, გორგასლის 3 (მე-2 სადარბაზო)")


def test_timeline_marks_firewall_block_red():
    out = lines([{"kind": "firewall_blocked", "sku": "A01", "merchant_id": "store_a",
                  "explanation_ka": "დამალული ბრძანება"},
                 {"kind": "tool", "name": "create_quote", "input": {}, "output": {"error": "x"}, "error": True},
                 {"kind": "payment", "status": "captured"}])
    assert [x.tone for x in out] == ["block", "block"]
    assert "Firewall-მა დაბლოკა A01" in out[0].text and "პატარა მთა" in out[0].text


# ---------- შესვლა გადატვირთვის შემდეგ და საუბრის გაგრძელება ----------

def test_saved_chat_can_be_continued():
    """მიზნის ბარათამდე → ახალი საუბარი → ძველის გახსნა → „გაგრძელება" → დასტური და ყიდვა იქვე გრძელდება."""
    at = app_with("ნაყიდია.")
    start(at)
    chat_id = at.session_state["chat_id"]
    at.button(key="new_chat").click().run()
    at.button(key=f"chat_{chat_id}").click().run()
    assert "resume_chat" in keys(at) and "intent_yes" not in keys(at)

    at.button(key="resume_chat").click().run()
    assert at.session_state["chat_id"] == chat_id and "intent_yes" in keys(at)
    at.button(key="intent_yes").click().run()
    assert "გადახდილია" in page(at)
    assert history.list_chats(uid(at))[0].status == "paid"


def test_existing_chat_continues_after_model_configuration_changes(monkeypatch):
    from datetime import UTC, datetime
    from ui import state

    guard, merchants, _, _ = build_system()
    calls = []
    fresh = SimpleNamespace(type="thinking", signature="fresh")
    tool = SimpleNamespace(type="tool_use", id="current_lookup", name="get_product",
                           input={"merchant_id": "store_a", "sku": "A01"})
    done = SimpleNamespace(type="text", text="არაფერი შევუკვეთე.")
    user = auth.register("ნინო", "resume@example.ge", "საიდუმლო-123")
    chat_id = history.new_id()
    original_dump = history.dump_session

    def legacy_dump(session):
        return {**original_dump(session), "llm": [
            {"role": "user", "content": "განვიხილოთ თერმოსი"},
            {"role": "assistant", "content": [
                {"type": "thinking", "signature": "old", "thinking": ""},
                {"type": "redacted_thinking", "data": "old"},
                {"type": "text", "text": "თერმოსი მონიშნულია."},
            ]},
        ]}

    with monkeypatch.context() as legacy:
        legacy.setattr(history, "dump_session", legacy_dump)
        history.save(user.id, chat_id, [("user", "განვიხილოთ თერმოსი"),
                                        ("assistant", "თერმოსი მონიშნულია.")], Session(user_id=user.id))

    def model(prompt, messages, tools):
        old = messages[1]["content"]
        assert old == [{"type": "text", "text": "თერმოსი მონიშნულია."}]
        if not calls:
            calls.append(prompt)
            assert messages[-1]["content"] == "არაფერი შეუკვეთო"
            return SimpleNamespace(stop_reason="tool_use", content=[fresh, tool])
        assert prompt == calls[0]
        assert messages[-2]["content"][0] is fresh
        assert messages[-1]["content"][0]["tool_use_id"] == tool.id
        return SimpleNamespace(stop_reason="end_turn", content=[done])

    dates = iter([datetime(2026, 12, 6, tzinfo=UTC), datetime(2026, 12, 7, tzinfo=UTC)])
    agent = ShoppingAgent(guard, merchants, llm=model, today=lambda: next(dates))
    monkeypatch.setattr(state, "build_agent", lambda: agent)
    token = auth.start_session(user.id)
    monkeypatch.setattr(state, "_cookie_token", lambda: token)
    at = AppTest.from_file(APP, default_timeout=30).run().switch_page("pages/agent.py").run()
    assert at.session_state["chat_id"] == chat_id
    at.chat_input[0].set_value("არაფერი შეუკვეთო").run()
    assert not at.exception and not at.error
    assert done.text in page(at) and "თერმოსი მონიშნულია." in page(at)
    saved = history.get_chat(user.id, chat_id).session
    assert saved.payment is None and saved.intent is None
    assert not any(b.get("type") in {"thinking", "redacted_thinking"}
                   for m in saved.messages if isinstance(m["content"], list) for b in m["content"])


def test_model_error_does_not_expose_provider_details():
    import anthropic
    import httpx
    from ui.state import friendly

    response = httpx.Response(400, request=httpx.Request("POST", "https://example.test/v1/messages"))
    err = anthropic.BadRequestError("Invalid signature in thinking block: provider details",
                                     response=response, body=None)
    assert friendly(err) == "აგენტმა პასუხი ვერ დაასრულა. შეგიძლიათ იმავე საუბარში ხელახლა სცადოთ."


def test_reload_restores_login_and_unfinished_chat(monkeypatch):
    """ახალი ჩანართი cookie-ით: შესული რჩება და ბოლო დაუსრულებელი საუბარი ისევ მიმდინარეა."""
    first = app_with("ნაყიდია.")
    start(first)
    user, chat_id = first.session_state["user"], first.session_state["chat_id"]
    token = auth.start_session(user.id)
    monkeypatch.setattr("ui.state._cookie_token", lambda: token)

    guard, merchants, _, _ = build_system()
    again = AppTest.from_file(APP, default_timeout=60)
    again.session_state["agent"] = ShoppingAgent(guard, merchants, llm=FakeLLM([]))
    again.run()
    assert not again.exception
    assert again.session_state["user"] == user and again.session_state["chat_id"] == chat_id
    assert "შენ ადგენ წესებს" in page(again)
    again.switch_page("pages/agent.py").run()
    assert "intent_yes" in keys(again) and again.chat_message


def test_guest_gets_content_landing_and_separate_auth_page():
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["agent"] = None
    at.run()
    assert "login_submit" not in keys(at) and "new_chat" not in keys(at)
    assert {"landing_demo_toggle", "landing_demo_replay"} <= keys(at)
    assert "დემო საუბრია სიმულირებული" in page(at) and "შენ ადგენ წესებს. აგენტი ყიდულობს." in page(at)
    assert any("სცადე" in item.value for item in at.markdown)
    assert any(link.label == "Agent Guard" for link in at.page_link)

    at.switch_page("pages/security.py").run()
    assert "რით გიცავთ" in page(at)
    assert any(link.label == "Agent Guard" for link in at.page_link)
    at.switch_page("pages/about.py").run()
    assert "გუნდი" in page(at)
    names = ["ლიზი დეკანოზიშვილი", "ლევან ნამიჩეიშვილი", "ანრი არკანია", "ოთარ კუხიანიძე"]
    about = page(at)
    assert all(heading in about for heading in ("რატომ ავაშენეთ", "შენ წყვეტ.", "ერთი შეკვეთის მაგალითი"))
    assert [about.index(name) for name in names] == sorted(about.index(name) for name in names)
    assert 'href="https://ge.linkedin.com/in/levan-namitcheishvili-884b4125a"' in about
    assert 'href="https://www.linkedin.com/in/lizidekanozishvili"' in about
    assert any(link.label == "მთავარ გვერდზე დაბრუნება" for link in at.page_link)

    at.switch_page("pages/login.py").run()
    assert "login_submit" in keys(at) and "landing_demo_toggle" not in keys(at)
    assert "შესვლა ან რეგისტრაცია" in page(at)
    assert any(link.label == "Agent Guard" for link in at.page_link)

    at.switch_page("pages/mandates.py").run()  # დახურული გვერდი პირდაპირი ბმულითაც
    assert "login_submit" in keys(at) and "ჩემი მანდატები" not in page(at)


def test_subscription_plans_page_explains_sandbox_status_and_removes_user_record():
    user = auth.register("ნინო", "plans@example.ge", "საიდუმლო-123")
    plan = personal_data.save_subscription_record(
        user.id, "membership", "უფასო მიწოდების გეგმა", "", 9.99, "monthly",
    )
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["agent"] = None
    at.session_state["user"] = user
    at.run()
    at.switch_page("pages/subscriptions.py").run()

    assert not at.exception
    assert any("ავტომატური შეკვეთა ან გადახდა არ შესრულდება" in item.value for item in at.warning)
    assert plan.name_ka in page(at)
    assert f"remove_plan_{plan.id}" in keys(at)
    at.button(key=f"remove_plan_{plan.id}").click().run()
    assert personal_data.subscription_records(user.id) == []


def test_guest_landing_demo_animates_conversation_without_agent():
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["agent"] = None
    at.run()
    text = page(at)
    assert all(part in text for part in (
        "ჩემი სტანდარტული ყავა", "ჩემი ჩვეულებრივი ყავა",
        "არაბიკა, 250 გ", "პროდუქტის პრეფერენციები აგენტს შეუძლია დაიმახსოვროს",
        "ერთი დასტური ძებნამდე", "დემო საუბრია სიმულირებული",
        "Agent Guard-ში ინახება", "თანხას არ ჩამოჭრის",
    ))
    assert {"landing_scenario_coffee", "landing_scenario_clothing",
            "landing_scenario_subscription"} <= keys(at)
    assert at.session_state["agent"] is None

    at.button(key="landing_scenario_clothing").click().run()
    assert at.session_state["landing_demo_scenario"] == "clothing"
    assert "ქურთუკი 239₾" in page(at) and "ცალკე არჩევანის გარეშე" in page(at)
    assert at.session_state["agent"] is None

    at.button(key="landing_scenario_subscription").click().run()
    assert at.session_state["landing_demo_scenario"] == "subscription"
    text = page(at)
    assert "ყავის ყოველთვიური მიწოდება და მიტანის წევრობა" in text
    assert "ყავა 20₾ თვეში, წევრობა 9.99₾ თვეში" in text
    assert "გეგმები შენახულია" in text and "მაღაზიაში არც გამოწერა გააქტიურებულა" in text
    assert "მომხმარებლის მაგალითია და არა მაღაზიის შეთავაზება" in text
    assert at.session_state["agent"] is None

    at.button(key="landing_demo_toggle").click().run()
    assert not at.exception and at.session_state["landing_demo_playing"] is False
    assert "ag-landing-demo is-paused" in page(at)

    at.button(key="landing_demo_replay").click().run()
    assert at.session_state["landing_demo_playing"] is True
    assert at.session_state["landing_demo_run"] == 3


# ---------- დემოს პანელი ----------

def app_script(steps: list) -> AppTest:
    guard, merchants, _, _ = build_system()
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = ShoppingAgent(guard, merchants, llm=FakeLLM(steps))
    at.session_state["user"] = auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")
    at.run()
    return at.switch_page("pages/agent.py").run()


def test_demo_buttons_on_start():
    at = app_with("x")
    assert {"demo_shop", "demo_food", "demo_subscription"} <= keys(at)
    assert "demo_shock" not in keys(at)
    assert all(element.label != "დემოს პარამეტრები" for element in at.get("expander"))
    assert [link.label for link in at.sidebar.get("page_link")] == ["მთავარ გვერდზე", "პროფილი"]


def test_demo_full_then_refund_button():
    at = app_script(script("ნაყიდია.", INTENT)[1:] + [
        [("request_refund", {"reason_code": "size_mismatch"})], "239₾ დაგიბრუნდებათ."])
    at.button(key="demo_shop").click().run()
    assert at.chat_message[0].markdown[0].value.startswith("შვილს ზამთრის ქურთუკი")
    at.button(key="intent_yes").click().run()
    assert "გადახდილია" in page(at) and "refund_ask" in keys(at)
    assert "demo_shop" not in keys(at)  # სცენარი მხოლოდ ახალ საუბარში

    at.button(key="refund_ask").click().run()
    assert not at.exception and not at.error
    text = page(at)
    assert "239₾" in text
    at.button(key="open_agent_audit").click().run()
    assert "თანხა დაბრუნდა" in page(at) and "ბარათზე ბრუნდება" in page(at)
    assert "refund_ask" not in keys(at)


def test_demo_decline_scenario():
    at = app_script(script("ბანკმა გადახდა უარყო, სცადეთ სხვა ბარათი.", INTENT)[1:])
    from ui.components.demo import demo_decline

    demo_decline(at.session_state["agent"])
    at.button(key="demo_shop").click().run()
    at.button(key="intent_yes").click().run()
    assert not at.exception
    text = page(at)
    assert "გადახდილია" not in text
    assert "ბანკმა გადახდა უარყო" in at.chat_message[-1].markdown[0].value
    at.button(key="open_agent_audit").click().run()
    assert "ბანკმა უარყო" in page(at)


@pytest.mark.parametrize(("key", "prompt"), [
    ("demo_food", "ერთი კაპუჩინო"),
    ("demo_subscription", "ფილმების სტრიმინგის"),
])
def test_daily_examples_open_normal_chat(key, prompt):
    at = app_script(["შემდეგი ნაბიჯი განვიხილოთ."])
    at.button(key=key).click().run()
    assert not at.exception
    assert at.chat_message[0].markdown[0].value.find(prompt) >= 0


def test_chat_quick_reply_sends_text_without_approval(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    at = app_with("unused")
    guard = Mock()
    at.session_state["agent"] = ShoppingAgent(
        guard, SimpleNamespace(ids=["store_main"]),
        llm=FakeLLM(["ამ ბიუჯეტში შესაბამის თერმოსს ვეძებ."]),
    )
    at.chat_input[0].set_value("თერმოსის ყიდვა მინდა").run()
    assert at.button(key="quick_reply_2_0").label == "0.5 ლ · 50 ₾-მდე"
    at.button(key="quick_reply_2_0").click().run()
    assert not at.exception
    assert "0.5 ლიტრიანი მინდა, 50 ლარამდე." in page(at)
    assert at.chat_input and not any(k.startswith("quick_reply_") for k in keys(at) if k)
    guard.propose_intent.assert_not_called()


def test_direct_agent_page_initializes_existing_cookie(monkeypatch):
    from ui import state

    user = auth.register("ნინო", "direct@example.ge", "საიდუმლო-123")
    token = auth.start_session(user.id)
    monkeypatch.setattr(state, "_cookie_token", lambda: token)
    guard, merchants, _, _ = build_system()
    monkeypatch.setattr(state, "build_agent", lambda: ShoppingAgent(guard, merchants, llm=FakeLLM([])))
    # AppTest treats a standalone page as its own root script; ignore unrelated navigation link registration.
    monkeypatch.setattr("streamlit.page_link", lambda *args, **kwargs: None)
    direct = AppTest.from_file(str(Path(APP).parent / "pages" / "agent.py"), default_timeout=30).run()
    assert not direct.exception
    assert direct.session_state["user"] == user
    assert direct.session_state["agent"] is not None and direct.chat_input


def test_no_exact_match_hides_old_cards_and_only_shows_options_as_buttons():
    at = app_with("unused")
    at.session_state["chat"] = [
        ("user", "მამაკაცის კლასიკური შარვალი მინდა"),
        ("assistant", "სამწუხაროდ, მამაკაცის კლასიკური შარვალი ვერ ვიპოვე. სხვა ტიპის შარვალი მოგიძებნოთ?\n"
                      "არჩევანი: ჯინსი | სპორტული | არა, მხოლოდ კლასიკური"),
    ]
    s = at.session_state["session"]
    s.recommendations = [{"merchant_id": "store_a", "sku": "A12",
                          "title_ka": "ბავშვის სათხილამურო შარვალი", "amount_minor": 14900}]
    at.run()
    assert not at.exception
    assert "ბავშვის სათხილამურო შარვალი" not in page(at)
    assert "არჩევანი:" not in page(at)
    assert at.button(key="quick_reply_2_0").label == "ჯინსი"


@pytest.mark.parametrize("stale_session", [False, True])
def test_buy_button_opens_checkout_without_llm_or_payment(monkeypatch, stale_session):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    at = app_with("unused")
    guard = Mock()
    guard.inspect.return_value = {"verdict": "clean"}
    row = {"sku": "MS-3", "title_ka": "თერმოსი", "images": [],
           "price": {"currency": "GEL", "amount_minor": 3500}}

    async def catalog(mid, tool, args):
        return row if tool == "get_product" else [row]

    model = Mock(side_effect=AssertionError("button must not call model"))
    class PreviousAgent(ShoppingAgent):
        start_selected_checkout = None

    cls = PreviousAgent if stale_session else ShoppingAgent
    at.session_state["agent"] = cls(
        guard, SimpleNamespace(ids=["store_main"], call=catalog), llm=model, checkout_forms=True)
    at.chat_input[0].set_value("მაჩვენე თერმოსი").run()
    monkeypatch.setattr("ui.state.store_accounts.tokens", lambda _: {"store_main": "synthetic-token"})
    at.button(key="buy_offer_store_main_MS-3").click().run()
    assert not at.exception and not at.error
    assert at.session_state["session"].pending["kind"] == "checkout_details"
    assert at.session_state["session"].pending["sku"] == "MS-3"
    guard.propose_intent.assert_not_called()
    guard.pay.assert_not_called()
    model.assert_not_called()


def test_linked_demo_card_hides_manual_entry(monkeypatch):
    from ui import payment_methods

    monkeypatch.setenv("TBC_MODE", "mock")
    at = app_with("unused")
    at.session_state["session"].pending = {"kind": "card", "merchant_id": "store_main",
                                           "cart_id": "test-cart", "amount": {"amount_minor": 800, "currency": "GEL"}}
    at.run()
    assert not at.exception
    assert "card_number" in {field.key for field in at.text_input}
    payment_methods.link_demo(uid(at), "visa_approved")
    at.run()
    assert not at.exception
    assert "use_demo_card_visa_approved" in keys(at)
    assert "card_number" not in {field.key for field in at.text_input}
    assert "გადახდა · 8₾" == at.button(key="use_demo_card_visa_approved").label
    assert "pay_other" in keys(at) and "pay_cancel_saved" in keys(at)
    assert not at.selectbox
    at.button(key="pay_other").click().run()
    assert not at.exception
    at.selectbox[0].set_value("manual").run()
    assert "card_number" in {field.key for field in at.text_input}
    assert "use_demo_card_visa_approved" not in keys(at)
    at.button(key="pay_other").click().run()
    assert "card_number" not in {field.key for field in at.text_input}


def test_profile_shortcut_is_available_from_agent_sidebar():
    at = app_with("unused")
    assert any(el.proto.label == "პროფილი" for el in at.sidebar.get("page_link"))
    at.switch_page("pages/account.py").run()
    assert not at.exception and "შეკვეთების პარამეტრები" in page(at)
