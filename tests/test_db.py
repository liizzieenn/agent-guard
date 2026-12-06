"""ბაზის განახლება (ui/db.py): dc547f3-ის ძველი სქემა → მიმდინარე, მონაცემები ინახება, კასკადი მუშაობს."""
import sqlite3

from ui import auth, db, history

# პირველი UI-ის (dc547f3) ცხრილები: chats-ს მფლობელი არ აქვს, mandates-ს ON DELETE CASCADE
OLD = """
CREATE TABLE chats (id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, messages TEXT NOT NULL, session TEXT NOT NULL);
CREATE TABLE mandates (id TEXT PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id), kind TEXT NOT NULL,
                       created_at TEXT NOT NULL, updated_at TEXT NOT NULL, doc TEXT NOT NULL);
INSERT INTO chats VALUES ('chat_old', 'ძველი', 'paid', 't', 't', '[]', '{}');
INSERT INTO mandates VALUES ('im_old', 'chat_old', 'intent', 't', 't', '{}');
"""


def test_old_database_is_upgraded(tmp_path, monkeypatch):
    file = tmp_path / "old.db"
    monkeypatch.setenv("AGENT_GUARD_DB", str(file))
    with sqlite3.connect(file) as conn:
        conn.executescript(OLD)

    user = auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")  # პირველი connect() ანახლებს
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.VERSION
        assert conn.execute("SELECT user_id FROM chats WHERE id = 'chat_old'").fetchone()[0] is None
        fk = conn.execute("PRAGMA foreign_key_list(mandates)").fetchone()
        assert fk["on_delete"] == "CASCADE"
        assert {"users", "sessions", "stores", "user_stores", "demo_payment_methods"} <= db._tables(conn)
        conn.execute("UPDATE chats SET user_id = ? WHERE id = 'chat_old'", (user.id,))
    assert [c.id for c in history.list_chats(user.id)] == ["chat_old"]
    assert history.delete_chat(user.id, "chat_old")  # ადრე: FOREIGN KEY constraint failed
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM mandates").fetchone()[0] == 0


def test_new_database_gets_current_version(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "new.db"))
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.VERSION
        assert set(db.TABLES) <= db._tables(conn)


def test_existing_v5_database_gets_removed_stores_without_losing_user(tmp_path, monkeypatch):
    path = tmp_path / "v5.db"
    monkeypatch.setenv("AGENT_GUARD_DB", str(path))
    user = auth.register("ნინო", "nino@example.ge", "საიდუმლო-123")
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE removed_stores")
        conn.execute("PRAGMA user_version = 5")
    with db.connect() as conn:
        assert "removed_stores" in db._tables(conn)
        assert conn.execute("SELECT email FROM users WHERE id = ?", (user.id,)).fetchone()[0] == user.email
