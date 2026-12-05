"""საუბრების ისტორია და დადასტურებული მანდატები SQLite ბაზაში.

ბაზის ფაილი: AGENT_GUARD_DB (ნაგულისხმევად data/agent_guard.db, data/ .gitignore-შია).
ორი ცხრილი:
  chats     ერთი საუბარი = ერთი სტრიქონი: სათაური, სტატუსი, ჩატი და სესიის ასლი UI-სთვის
  mandates  ხელმოწერილი მანდატების ასლები (intent, cart) იმ საუბრიდან, სადაც შეიქმნა

Mandate service მანდატებს მეხსიერებაში ინახავს და გადატვირთვისას კარგავს. ეს ბაზა მომხმარებლის
მხარის ჩანაწერია: „ჩემი მანდატები" აქედან კითხულობს, ნამდვილობას კი სერვისთან ამოწმებს.
"""
import json
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from agent.loop import Session
from common import config

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "agent_guard.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    id         TEXT PRIMARY KEY,
    title      TEXT NOT NULL,
    status     TEXT NOT NULL,   -- open | waiting | paid | cancelled
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    messages   TEXT NOT NULL,   -- JSON [[role, text], ...]: ის, რაც ჩატში ჩანს
    session    TEXT NOT NULL    -- JSON: Session-ის ასლი LLM-ის შიდა შეტყობინებების გარეშე
);
CREATE TABLE IF NOT EXISTS mandates (
    id         TEXT PRIMARY KEY,
    chat_id    TEXT NOT NULL REFERENCES chats(id),
    kind       TEXT NOT NULL,   -- intent | cart
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    doc        TEXT NOT NULL    -- ხელმოწერილი მანდატი JSON-ად
);
CREATE INDEX IF NOT EXISTS mandates_by_chat ON mandates(chat_id);
"""


@dataclass
class ChatRow:
    """sidebar-ის სიისთვის."""
    id: str
    title: str
    status: str
    updated_at: str


@dataclass
class SavedChat:
    id: str
    title: str
    updated_at: str
    messages: list[tuple[str, str]]
    session: Session


@dataclass
class MandateRecord:
    """„ჩემი მანდატები"-ს ერთი ბარათი: დადასტურებული intent, მისი კალათები და გადახდის შედეგი."""
    intent: dict
    carts: list[dict]
    payment: dict | None
    chat_id: str
    chat_title: str


# ---------- კავშირი ----------

def db_path() -> Path:
    return Path(config.env("AGENT_GUARD_DB", str(DEFAULT_DB)))


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        with conn:  # commit ან rollback
            yield conn
    finally:
        conn.close()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def new_id() -> str:
    return "chat_" + uuid.uuid4().hex[:12]


# ---------- Session ↔ JSON ----------

def dump_session(s: Session) -> dict:
    return {"trace_id": s.trace_id, "intent": s.intent, "quotes": s.quotes, "carts": s.carts,
            "payment": s.payment, "pending": s.pending, "events": s.events,
            "products": [[m, sku, p] for (m, sku), p in s.products.items()],
            "blocked": [list(k) for k in s.blocked]}


def load_session(d: dict) -> Session:
    return Session(trace_id=d.get("trace_id"), intent=d.get("intent"), quotes=d.get("quotes", {}),
                   carts=d.get("carts", {}), payment=d.get("payment"), pending=d.get("pending"),
                   events=d.get("events", []),
                   products={(m, sku): p for m, sku, p in d.get("products", [])},
                   blocked={(m, sku) for m, sku in d.get("blocked", [])})


def chat_status(s: Session) -> str:
    """paid | waiting | cancelled | open"""
    if s.payment and s.payment.get("status") == "captured":
        return "paid"
    if s.pending:
        return "waiting"
    if any(e.get("kind") == "intent_rejected" or (e.get("kind") == "payment_human" and not e.get("approve"))
           for e in s.events):
        return "cancelled"
    return "open"


def title_of(messages: list[tuple[str, str]], limit: int = 48) -> str:
    first = next((text for role, text in messages if role == "user"), "ახალი საუბარი")
    first = re.sub(r"\s+", " ", first).strip()
    return first if len(first) <= limit else first[:limit - 1].rstrip() + "…"


def _dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


# ---------- ჩაწერა ----------

def save(chat_id: str, messages: list[tuple[str, str]], s: Session) -> None:
    """საუბრის და მისი მანდატების შენახვა (ან განახლება). ცარიელ საუბარს არ ვინახავთ."""
    if not messages:
        return
    now = _now()
    with _db() as db:
        db.execute(
            "INSERT INTO chats (id, title, status, created_at, updated_at, messages, session) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET title = excluded.title, "
            "status = excluded.status, updated_at = excluded.updated_at, messages = excluded.messages, "
            "session = excluded.session",
            (chat_id, title_of(messages), chat_status(s), now, now, _dumps(messages), _dumps(dump_session(s))))
        docs = ([("intent", s.intent)] if s.intent else []) + [("cart", c) for c in s.carts.values()]
        for kind, doc in docs:
            db.execute(
                "INSERT INTO mandates (id, chat_id, kind, created_at, updated_at, doc) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET updated_at = excluded.updated_at, doc = excluded.doc",
                (doc["id"], chat_id, kind, str(doc.get("created_at") or now), now, _dumps(doc)))


# ---------- წაკითხვა ----------

def list_chats(limit: int = 30) -> list[ChatRow]:
    with _db() as db:
        rows = db.execute("SELECT id, title, status, updated_at FROM chats ORDER BY updated_at DESC, rowid DESC "
                          "LIMIT ?", (limit,)).fetchall()
    return [ChatRow(**dict(r)) for r in rows]


def get_chat(chat_id: str) -> SavedChat | None:
    with _db() as db:
        r = db.execute("SELECT id, title, updated_at, messages, session FROM chats WHERE id = ?",
                       (chat_id,)).fetchone()
    if r is None:
        return None
    return SavedChat(id=r["id"], title=r["title"], updated_at=r["updated_at"],
                     messages=[(role, text) for role, text in json.loads(r["messages"])],
                     session=load_session(json.loads(r["session"])))


def confirmed_mandates() -> list[MandateRecord]:
    """მომხმარებლის მიერ დადასტურებული მიზნები (approved_by შევსებულია), ახლები ზემოთ."""
    with _db() as db:
        intents = db.execute(
            "SELECT m.doc, m.chat_id, c.title, c.session FROM mandates m JOIN chats c ON c.id = m.chat_id "
            "WHERE m.kind = 'intent' ORDER BY m.created_at DESC").fetchall()
        carts = db.execute("SELECT doc FROM mandates WHERE kind = 'cart' ORDER BY created_at").fetchall()
    by_intent: dict[str, list[dict]] = {}
    for row in carts:
        cart = json.loads(row["doc"])
        by_intent.setdefault(cart.get("intent_id", ""), []).append(cart)
    out = []
    for row in intents:
        intent = json.loads(row["doc"])
        if not intent.get("approved_by"):
            continue
        out.append(MandateRecord(intent=intent, carts=by_intent.get(intent["id"], []),
                                 payment=json.loads(row["session"]).get("payment"),
                                 chat_id=row["chat_id"], chat_title=row["title"]))
    return out
