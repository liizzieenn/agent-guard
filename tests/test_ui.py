"""UI-ის ტესტი Streamlit-ის AppTest-ით: რეალური აგენტი და v0.2 სერვისები (in-process), ყალბი LLM.
ღილაკებს ვაჭერთ ისე, როგორც ადამიანი: მაგალითი → აგენტი მისამართს კითხულობს → პასუხი ჩატში →
„ვადასტურებ" → „გადახდა 239₾"."""
from datetime import date, timedelta
from pathlib import Path

from streamlit.testing.v1 import AppTest

from agent.loop import ShoppingAgent
from tests.test_agent import INTENT, INTENT_TIGHT, FakeLLM, build_system
from ui.format import address, day, deadline, gel, tbilisi_time
from ui.timeline import lines

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")
ASK_ADDRESS = "სად მოგიტანოთ? მითხარით მიმღების სახელი, ტელეფონი და მისამართი."
ADDRESS = "ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას გამზ. 12, ბინა 5"
# ვადა დღეიდან 6 დღეში: მაღაზიის მიწოდება (3 დღე) ყოველთვის ეტევა, ტესტი თარიღზე არ არის მიბმული
DELIVER_BY = (date.today() + timedelta(days=6)).isoformat()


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


def app_with(final: str, intent: dict = INTENT) -> AppTest:
    """INTENT (250₾) → Firewall: allow. INTENT_TIGHT (230₾) → 239₾ 4%-ით აჭარბებს → ask_human."""
    guard, merchants, _, _ = build_system()
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = ShoppingAgent(guard, merchants, llm=FakeLLM(script(final, intent)))
    return at.run()


def start(at: AppTest) -> AppTest:
    """მაგალითი → აგენტის შეკითხვა → მისამართი ჩატში → მიზნის ბარათი."""
    at.button(key="example").click().run()
    at.chat_input[0].set_value(ADDRESS).run()
    return at


def page(at: AppTest) -> str:
    return "\n".join(m.value for m in at.markdown) + "\n" + "\n".join(m.value for m in at.caption)


def keys(at: AppTest) -> set:
    return {b.key for b in at.button}


def test_start_page():
    at = app_with("x")
    assert not at.exception
    assert "example" in keys(at)
    assert "რა გინდათ იყიდოთ?" in page(at) and {"demo_full", "demo_budget", "demo_decline"} <= keys(at)


def test_full_flow_with_ask_human():
    at = app_with("გადახდა დასრულდა, ქურთუკი 9 დეკემბერს მოვა.", INTENT_TIGHT)
    at.button(key="example").click().run()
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
    assert "ბარათზე დაიბლოკა 276₾" in text
    assert "Firewall-მა დაბლოკა" in text  # store_a-ს injection, ნამდვილი დეტექტორით
    assert any(e.label == "რა ეწერა პროდუქტის ტექსტში" for e in at.expander)

    at.button(key="pay_yes").click().run()
    assert not at.exception and not at.error
    text = page(at)
    assert "გადახდილია" in text and "239₾" in text and "ord_" in text and "ნინო ბერიძე" in text
    assert at.chat_message[-1].markdown[0].value.startswith("გადახდა დასრულდა")
    assert "შესრულდა" in text  # მიზნის სტატუსი: consumed


def test_user_rejects_payment():
    at = app_with("კარგი, არ ვიყიდი.", INTENT_TIGHT)
    start(at)
    at.button(key="intent_yes").click().run()
    at.button(key="pay_no").click().run()
    assert "გადახდილია" not in page(at)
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
    assert "თქვენ მიზანი არ დაადასტურეთ" in page(at)


def test_new_conversation_resets():
    at = app_with("ნაყიდია.")
    at.button(key="example").click().run()
    at.button(key="new_chat").click().run()
    assert "example" in keys(at) and not at.chat_message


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


# ---------- დემოს პანელი ----------

def app_script(steps: list) -> AppTest:
    guard, merchants, _, _ = build_system()
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = ShoppingAgent(guard, merchants, llm=FakeLLM(steps))
    return at.run()


def test_demo_buttons_on_start():
    at = app_with("x")
    assert {"demo_full", "demo_budget", "demo_decline", "demo_shock"} <= keys(at)


def test_demo_full_then_refund_button():
    at = app_script(script("ნაყიდია.", INTENT)[1:] + [
        [("request_refund", {"reason_code": "size_mismatch"})], "239₾ დაგიბრუნდებათ."])
    at.button(key="demo_full").click().run()
    assert at.chat_message[0].markdown[0].value.startswith("შვილს ზამთრის ქურთუკი")
    at.button(key="intent_yes").click().run()
    assert "გადახდილია" in page(at) and "refund_ask" in keys(at)
    assert "demo_full" not in keys(at)  # სცენარი მხოლოდ ახალ საუბარში

    at.button(key="refund_ask").click().run()
    assert not at.exception and not at.error
    text = page(at)
    assert "თანხა დაბრუნდა" in text and "ბარათზე ბრუნდება 239₾" in text
    assert "refund_ask" not in keys(at)


def test_demo_decline_scenario():
    at = app_script(script("ბანკმა გადახდა უარყო, სცადეთ სხვა ბარათი.", INTENT)[1:])
    at.button(key="demo_decline").click().run()
    at.button(key="intent_yes").click().run()
    assert not at.exception
    text = page(at)
    assert "გადახდილია" not in text and "ბანკმა უარყო" in text
