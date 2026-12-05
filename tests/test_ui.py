"""UI-ის ტესტი Streamlit-ის AppTest-ით: რეალური აგენტი და v0.2 სერვისები (in-process), ყალბი LLM.
ღილაკებს ვაჭერთ ისე, როგორც ადამიანი: მაგალითი → აგენტი მისამართს კითხულობს → პასუხი ჩატში →
„ვადასტურებ" → „გადახდა 244₾"."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from agent.loop import ShoppingAgent
from tests.test_agent import INTENT, FakeLLM, build_system
from ui.format import address, day, deadline, gel, tbilisi_time
from ui.timeline import lines

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")
ASK_ADDRESS = "სად მოგიტანოთ? მითხარით მიმღების სახელი, ტელეფონი და მისამართი."
ADDRESS = "ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას გამზ. 12, ბინა 5"


def script(final: str) -> list:
    return [
        ASK_ADDRESS,  # მაგალითში მისამართი არ წერია: აგენტი ჯერ კითხულობს
        [("propose_intent", {**INTENT, "deliver_by": "2026-12-11"})],
        [("search_products", {"merchant_id": "store_a", "query_ka": "ქურთუკი", "size": "128"}),
         ("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_b", "sku": "B-JKT-128-NAVY", "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})],
        final,
    ]


def app_with(verdict: str, final: str) -> AppTest:
    guard, merchants, _, _ = build_system(verdict)
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = ShoppingAgent(guard, merchants, llm=FakeLLM(script(final)))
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
    at = app_with("allow", "x")
    assert not at.exception
    assert "example" in keys(at)
    assert "მიზანი" in page(at) and "რა ხდება შიგნით" in page(at)


def test_full_flow_with_ask_human():
    at = app_with("ask_human", "გადახდა დასრულდა, ქურთუკი 9 დეკემბერს მოვა.")
    at.button(key="example").click().run()
    # მისამართის გარეშე ყიდვა არ იწყება: აგენტი კითხულობს, ჩატი ღიაა, ბარათი ჯერ არ არის
    assert at.chat_message[-1].markdown[0].value == ASK_ADDRESS
    assert not at.chat_input[0].disabled and "intent_yes" not in keys(at)

    at.chat_input[0].set_value(ADDRESS).run()
    # Intent-ის ბარათი: ბიუჯეტი, hold, ვადა თბილისის დროით, მისამართი; ჩატი დაკეტილია დასტურამდე
    text = page(at)
    assert "დაადასტურეთ მიზანი და მისამართი" in text and "250₾" in text and "300₾" in text
    assert "11 დეკ (პარასკევი) ბოლომდე" in text
    assert "ნინო ბერიძე · 599 12 34 56" in text and "თბილისი, ვაჟა-ფშაველას გამზ. 12, ბინა 5" in text
    assert at.chat_input[0].disabled

    at.button(key="intent_yes").click().run()
    assert "pay_yes" in keys(at)
    text = page(at)
    assert "დაადასტურეთ 244₾ გადახდა?" in text
    assert "ბარათზე დაიბლოკა 300₾" in text
    assert "Firewall-მა დაბლოკა" in text  # store_a-ს injection

    at.button(key="pay_yes").click().run()
    assert not at.exception and not at.error
    text = page(at)
    assert "გადახდილია" in text and "244₾" in text and "ord_" in text and "ნინო ბერიძე" in text
    assert at.chat_message[-1].markdown[0].value.startswith("გადახდა დასრულდა")
    assert "შესრულდა" in text  # მიზნის სტატუსი: consumed


def test_user_rejects_payment():
    at = app_with("ask_human", "კარგი, არ ვიყიდი.")
    start(at)
    at.button(key="intent_yes").click().run()
    at.button(key="pay_no").click().run()
    assert "გადახდილია" not in page(at)
    assert "თქვენ უარყავით გადახდა" in page(at)


def test_direct_allow_needs_no_payment_card():
    at = app_with("allow", "ნაყიდია.")
    start(at)
    at.button(key="intent_yes").click().run()
    assert "pay_yes" not in keys(at)
    assert "გადახდილია" in page(at)


def test_intent_rejected_keeps_chat_open():
    at = app_with("allow", "კარგი, მითხარით სხვა რამე.")
    start(at)
    at.button(key="intent_no").click().run()
    assert not at.chat_input[0].disabled
    assert "თქვენ მიზანი არ დაადასტურეთ" in page(at)


def test_new_conversation_resets():
    at = app_with("allow", "ნაყიდია.")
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
