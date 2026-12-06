"""Receipt-based repeat has an explicit quote and cannot bypass confirmation."""
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from agent.loop import Session
from tests.test_receipts_ui import payment
from tests.test_ui import APP, keys, page
from ui import auth


@pytest.fixture
def repeat_page(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "repeat.db"))
    user = auth.register("სატესტო", "repeat-receipts@example.ge", "Local-receipts-123")
    calls = []

    async def prepare_repeat(s, key):
        calls.append(("prepare", key))
        s.pending = {"kind": "repeat_confirm", "receipt_key": key, "quote_id": "quote_repeat",
                     "title": "კალამი", "quantity": 3,
                     "total": {"amount_minor": 1800, "currency": "GEL"},
                     "shipping": {"amount_minor": 500, "currency": "GEL"}}
        return "შეამოწმეთ განმეორებითი შეკვეთა."

    async def confirm_repeat(s, approved, quote_id):
        assert quote_id == s.pending["quote_id"]
        calls.append(("confirm", s.pending["receipt_key"], approved))
        s.pending = None
        return "დადასტურდა." if approved else "გაუქმდა."

    at = AppTest.from_file(APP)
    at.session_state["user"] = user
    at.session_state["agent"] = SimpleNamespace(prepare_repeat_from_receipt=prepare_repeat,
                                                 confirm_repeat_purchase=confirm_repeat)
    at.run().switch_page("pages/agent.py").run()
    saved = [{"key": "payment_id:payment_101", "after": 2, "payment": payment(101), "cart": {}, "method": None},
             {"key": "payment_id:payment_303", "after": 4, "payment": payment(303, "refunded"),
              "cart": {}, "method": None}]
    s = Session(user_id=user.id, receipts=saved, payment=payment(202, "pay_on_delivery"))
    at.session_state["session"] = s
    at.session_state["chat"] = [
        ("user", "კალამი"), ("assistant", "პირველი შეკვეთა გაფორმდა."),
        ("user", "სხვა ნივთი"), ("assistant", "შეკვეთა დაბრუნდა."),
        ("user", "თერმოსი"), ("assistant", "ბოლო შეკვეთა გაფორმდა."),
    ]
    # Explicitly anchor the newest receipt to avoid legacy text heuristics in this fixture.
    s.receipts.append({"key": "payment_id:payment_202", "after": 6, "payment": payment(202, "pay_on_delivery"),
                       "cart": {}, "method": "cash_on_delivery"})
    at.run()
    return at, calls


@pytest.mark.parametrize(("position", "expected_receipt", "approve"), [
    (0, "payment_id:payment_101", False),
    (2, "payment_id:payment_202", True),
])
def test_repeat_from_any_completed_receipt_requires_new_exact_quote(repeat_page, position, expected_receipt, approve):
    at, calls = repeat_page
    assert not at.exception
    assert {key for key in keys(at) if key and key.endswith("_repeat")} == {"card_done_0_repeat", "card_done_2_repeat"}
    assert at.button(key=f"card_done_{position}_repeat").label == "იგივე კიდევ ვიყიდო"
    assert not calls

    at.button(key=f"card_done_{position}_repeat").click().run()
    assert not at.exception and calls == [("prepare", expected_receipt)]
    assert all(not key.endswith("_repeat") for key in keys(at) if key)
    assert not at.chat_input[0].disabled and at.chat_input[0].placeholder == "კი, ვიყიდო / არა"
    assert not any(key and key.startswith("checkout_details") for key in keys(at))
    content = page(at)
    assert all(text in content for text in ("განმეორებითი შეკვეთა", "რაოდენობა", "კალამი", "18", "5"))

    action = "yes" if approve else "no"
    assert at.button(key=f"repeat_confirm_quote_repeat_{action}").label == ("კი, ვიყიდო" if approve else "არა")
    at.button(key=f"repeat_confirm_quote_repeat_{action}").click().run()
    assert not at.exception
    assert calls == [("prepare", expected_receipt), ("confirm", expected_receipt, approve)]
    assert at.session_state["session"].pending is None
