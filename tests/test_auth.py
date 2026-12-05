"""მომხმარებლები და მონაცემების იზოლაცია (ui/auth.py, ui/history.py, ui/db.py) და შესვლის გვერდები (AppTest)."""
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from agent.loop import Session
from ui import auth, db, history

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")
PASSWORD = "საიდუმლო-123"


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "test.db"))


def nino() -> auth.User:
    return auth.register("ნინო", "Nino@Example.ge", PASSWORD)


def save_chat(user: auth.User, chat_id: str, approved: bool = True) -> None:
    intent = {"id": f"int_{chat_id}", "approved_by": user.id if approved else None, "created_at": db.now()}
    history.save(user.id, chat_id, [("user", "ქურთუკი მინდა")], Session(user_id=user.id, intent=intent))


# ---------- პაროლი, რეგისტრაცია, შესვლა ----------

def test_password_is_hashed_and_checked():
    stored = auth.hash_password(PASSWORD)
    assert PASSWORD not in stored and stored.startswith("scrypt$")
    assert auth.check_password(PASSWORD, stored)
    assert not auth.check_password("სხვა-პაროლი", stored)
    assert not auth.check_password(PASSWORD, "გაფუჭებული")


def test_register_and_login():
    user = nino()
    assert user.email == "nino@example.ge"  # ელფოსტა პატარა ასოებით
    assert auth.login("  NINO@example.ge ", PASSWORD) == user
    with db.connect() as conn:
        assert PASSWORD not in conn.execute("SELECT password_hash FROM users").fetchone()[0]


@pytest.mark.parametrize("name, email, password, error", [
    ("ნ", "a@b.ge", PASSWORD, "სახელი"),
    ("ნინო", "არა-ელფოსტა", PASSWORD, "ელფოსტის"),
    ("ნინო", "a@b.ge", "მოკლე", "პაროლი"),
])
def test_register_validates(name, email, password, error):
    with pytest.raises(auth.AuthError, match=error):
        auth.register(name, email, password)


def test_duplicate_email_and_wrong_password():
    nino()
    with pytest.raises(auth.AuthError, match="უკვე არსებობს"):
        auth.register("სხვა ნინო", "nino@example.ge", PASSWORD)
    for email, password in [("nino@example.ge", "არასწორი-პაროლი"), ("nobody@example.ge", PASSWORD)]:
        with pytest.raises(auth.AuthError, match="ელფოსტა ან პაროლი არასწორია"):  # ერთი და იგივე პასუხი
            auth.login(email, password)


# ---------- სესია (cookie-ს token) ----------

def test_session_token_roundtrip_and_logout():
    user = nino()
    token = auth.start_session(user.id)
    assert auth.user_for_token(token) == user
    with db.connect() as conn:
        assert token not in {r[0] for r in conn.execute("SELECT token_hash FROM sessions")}  # მხოლოდ ჰეში
    assert auth.user_for_token("გამოგონილი") is None and auth.user_for_token(None) is None
    auth.end_session(token)
    assert auth.user_for_token(token) is None


def test_expired_session_is_rejected():
    user = nino()
    token = auth.start_session(user.id)
    past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat(timespec="seconds")
    with db.connect() as conn:
        conn.execute("UPDATE sessions SET expires_at = ?", (past,))
    assert auth.user_for_token(token) is None


# ---------- მონაცემები: თითოეულს თავისი ----------

def test_users_see_only_their_own_chats():
    a, b = nino(), auth.register("ლიზი", "lizi@example.ge", PASSWORD)
    save_chat(a, "chat_a")
    save_chat(b, "chat_b")
    assert [c.id for c in history.list_chats(a.id)] == ["chat_a"]
    assert history.get_chat(a.id, "chat_b") is None
    assert [r.chat_id for r in history.confirmed_mandates(b.id)] == ["chat_b"]
    assert not history.delete_chat(a.id, "chat_b")  # სხვისას ვერ წაშლის
    with pytest.raises(PermissionError):
        history.save(a.id, "chat_b", [("user", "გადაწერა")], Session())
    assert history.get_chat(b.id, "chat_b") is not None


def test_delete_chats_and_account_cascade():
    user = nino()
    save_chat(user, "chat_1")
    save_chat(user, "chat_2")
    assert history.delete_chat(user.id, "chat_1")
    assert [c.id for c in history.list_chats(user.id)] == ["chat_2"]
    assert history.export(user.id)["mandates"][0]["chat_id"] == "chat_2"

    token = auth.start_session(user.id)
    with pytest.raises(auth.AuthError):
        auth.delete_account(user.id, "არასწორი-პაროლი")
    auth.delete_account(user.id, PASSWORD)
    assert auth.user_for_token(token) is None
    with db.connect() as conn:
        assert [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("users", "sessions", "chats", "mandates")] == [0, 0, 0, 0]


def test_saved_session_keeps_llm_memory():
    user = nino()
    s = Session(user_id=user.id, messages=[{"role": "user", "content": "ქურთუკი"}])
    history.save(user.id, "chat_1", [("user", "ქურთუკი")], s)
    saved = history.get_chat(user.id, "chat_1")
    assert saved is not None and saved.session.messages == s.messages and saved.session.user_id == user.id


# ---------- გვერდები (AppTest) ----------

def guest() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["agent"] = None
    return at.run()


def keys(at: AppTest) -> set:
    return {b.key for b in at.button}


def test_guest_sees_login_and_registers():
    at = guest()
    assert not at.exception and "login_submit" not in keys(at) and "new_chat" not in keys(at)
    assert any("სცადე" in item.value for item in at.markdown)
    assert any("Agent Guard" in item.value for item in at.markdown)
    at.switch_page("pages/login.py").run()
    assert "login_submit" in keys(at)
    at.text_input(key="reg_name").input("ლიზი")
    at.text_input(key="reg_email").input("lizi@example.ge")
    at.text_input(key="reg_password").input(PASSWORD)
    at.text_input(key="reg_again").input(PASSWORD)
    at.button(key="reg_submit").click().run()
    assert not at.exception
    assert at.session_state["user"].email == "lizi@example.ge"
    assert "new_chat" in keys(at) and "logout" in keys(at)
    assert auth.user_for_token(at.session_state["token"]) == at.session_state["user"]


def test_wrong_password_shows_error_then_login_and_logout():
    nino()
    at = guest()
    at.switch_page("pages/login.py").run()
    at.text_input(key="login_email").input("nino@example.ge")
    at.text_input(key="login_password").input("არასწორი-პაროლი")
    at.button(key="login_submit").click().run()
    assert at.error and "არასწორია" in at.error[0].value and at.session_state["user"] is None

    at.text_input(key="login_password").input(PASSWORD)
    at.button(key="login_submit").click().run()
    token = at.session_state["token"]
    assert at.session_state["user"].name == "ნინო"

    at.button(key="logout").click().run()
    assert at.session_state["user"] is None and "login_submit" in keys(at)
    assert auth.user_for_token(token) is None  # სესია ბაზიდანაც წაიშალა


def test_account_page_deletes_a_chat():
    user = nino()
    save_chat(user, "chat_1")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["agent"] = None
    at.session_state["user"] = user
    at.run()
    at.switch_page("pages/account.py").run()
    assert not at.exception and "del_chat_1" in keys(at)
    at.button(key="del_chat_1").click().run()
    assert history.list_chats(user.id) == [] and "del_chat_1" not in keys(at)
