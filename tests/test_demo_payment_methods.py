"""მომხმარებლისთვის განცალკევებული სატესტო ბარათები და გადახდის გვერდი."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from agent.loop import ShoppingAgent
from tests.test_agent import FakeLLM, build_system
from ui import auth, db, payment_methods

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "test.db"))


def _user(name: str, email: str) -> auth.User:
    return auth.register(name, email, "საიდუმლო-123")


def test_linked_cards_are_user_scoped_and_only_keep_profile_metadata(isolated_db):
    owner = _user("ნინო", "nino@example.ge")
    other = _user("ანა", "ana@example.ge")
    payment_methods.link_demo(owner.id, "visa_approved")

    [card] = payment_methods.for_user(owner.id)
    assert card.label == "Visa ···· 6666" and card.is_default
    assert payment_methods.for_user(other.id) == []
    credentials = payment_methods.checkout_credentials(owner.id, "visa_approved")
    assert credentials["number"].endswith("6666")
    with pytest.raises(payment_methods.PaymentMethodError):
        payment_methods.checkout_credentials(other.id, "visa_approved")

    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM demo_payment_methods").fetchall()
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(demo_payment_methods)")}
    assert len(rows) == 1 and rows[0]["profile_id"] == "visa_approved"
    assert not {"number", "cvc", "expiry"} & columns


def test_default_card_is_replaced_when_unlinked(isolated_db):
    user = _user("ნინო", "nino@example.ge")
    payment_methods.link_demo(user.id, "visa_approved")
    payment_methods.link_demo(user.id, "visa_declined")
    payment_methods.set_default(user.id, "visa_declined")

    selected = payment_methods.default_for_user(user.id)
    assert selected is not None and selected.profile_id == "visa_declined"
    assert payment_methods.unlink(user.id, "visa_declined")
    selected = payment_methods.default_for_user(user.id)
    assert selected is not None and selected.profile_id == "visa_approved"


def test_payment_methods_page_links_and_displays_only_masked_demo_card(isolated_db):
    user = _user("ნინო", "nino@example.ge")
    guard, merchants, _, _ = build_system()
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["agent"] = ShoppingAgent(guard, merchants, llm=FakeLLM([]))
    at.session_state["user"] = user
    at.run()

    at.switch_page("pages/payment_methods.py").run()
    assert not at.exception and "ბარათი ჯერ მიბმული არ არის" in "\n".join(
        item.value for item in at.markdown if not item.value.startswith("<style>")
    )
    at.button(key="pm_link_visa_approved").click().run()

    text = "\n".join(item.value for item in at.markdown if not item.value.startswith("<style>"))
    assert not at.exception and "Visa" in text and "6666" in text and "დემო" in text
    assert "4444555511116666" not in text and "4000000000000002" not in text
    assert "12/30" not in text and "CVC" not in text
