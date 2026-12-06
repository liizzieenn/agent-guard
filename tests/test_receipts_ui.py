"""Completed orders never move down with the composer or newer purchases."""
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from agent.loop import Session
from tests.test_ui import APP, keys, page, uid
from ui import auth, history


def payment(number, status="captured"):
    return {"payment_id": f"payment_{number}", "order_id": number,
            "status": status, "amount": {"amount_minor": 4000, "currency": "GEL"}}


def test_receipts_stay_at_successful_turns_and_only_latest_has_actions(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "receipts.db"))
    user = auth.register("სატესტო", "receipts@example.ge", "Local-receipts-123")

    async def send(s, message):
        if message == "მეორე ნივთი შევუკვეთოთ":
            s.payment = payment(202)
            return "მეორე შეკვეთა მზადაა."
        return "ეს ახალი თემაა."

    at = AppTest.from_file(APP)
    at.session_state["user"] = user
    at.session_state["agent"] = SimpleNamespace(send=send)
    at.run().switch_page("pages/agent.py").run()
    # An old saved chat has a completed payment but no receipt marker.
    at.session_state["session"] = Session(user_id=user.id, payment=payment(101))
    at.session_state["chat"] = [("user", "თერმოსი"), ("assistant", "შეკვეთა გაფორმდა.")]
    at.run()
    assert "refund_ask" in keys(at)

    at.chat_input[0].set_value("შემდეგი კითხვა").run()
    assert not at.exception
    text = page(at)
    assert text.index("შეკვეთა გაფორმდა.") < text.index("<code>101</code>") < text.index("შემდეგი კითხვა")
    assert text.count("<code>101</code>") == 1

    at.chat_input[0].set_value("მეორე ნივთი შევუკვეთოთ").run()
    assert not at.exception
    text = page(at)
    assert text.index("<code>101</code>") < text.index("მეორე ნივთი შევუკვეთოთ")
    assert text.index("მეორე შეკვეთა მზადაა.") < text.index("<code>202</code>")
    assert text.count("<code>101</code>") == 1 and text.count("<code>202</code>") == 1
    assert sum(btn.key == "refund_ask" for btn in at.button) == 1
    saved = history.get_chat(uid(at), at.session_state["chat_id"])
    assert [row["after"] for row in saved.session.receipts] == [2, 6]
