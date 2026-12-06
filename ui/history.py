"""საუბრების ისტორია და დადასტურებული მანდატები, თითოეული მომხმარებლისთვის ცალკე (ცხრილები: ui/db.py).

  chats     ერთი საუბარი = ერთი სტრიქონი: მფლობელი, სათაური, სტატუსი, ჩატი და სესიის ასლი UI-სთვის
  mandates  ხელმოწერილი მანდატების ასლები (intent, cart) იმ საუბრიდან, სადაც შეიქმნა

ყოველი წაკითხვა და წაშლა user_id-ით იფილტრება: სხვისი საუბრის id-ის ცოდნა არაფერს იძლევა.
Mandate service მანდატებს მეხსიერებაში ინახავს და გადატვირთვისას კარგავს. ეს ბაზა მომხმარებლის
მხარის ჩანაწერია: „ჩემი მანდატები" აქედან კითხულობს, ნამდვილობას კი სერვისთან ამოწმებს.
"""
import json
import re
import uuid
from dataclasses import dataclass

from agent.loop import Session, without_thinking
from ui import db
from ui.format import ORDER_DONE


@dataclass
class ChatRow:
    """sidebar-ის და „ჩემი ანგარიშის" სიისთვის."""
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


def new_id() -> str:
    return "chat_" + uuid.uuid4().hex[:12]


# ---------- Session ↔ JSON ----------

def _plain(obj):
    """LLM-ის ბლოკები (SDK-ის ობიექტები) JSON-ად, რომ საუბარი გადატვირთვის შემდეგ გაგრძელდეს."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(exclude_none=True)
    return vars(obj) if hasattr(obj, "__dict__") else str(obj)


def dump_session(s: Session) -> dict:
    return {"user_id": s.user_id, "llm": json.loads(json.dumps(without_thinking(s.messages), default=_plain)), "trace_id": s.trace_id, "intent": s.intent, "quotes": s.quotes, "carts": s.carts,
            "payment": s.payment, "pending": s.pending, "events": s.events,
            "products": [[m, sku, p] for (m, sku), p in s.products.items()],
            "blocked": [list(k) for k in s.blocked], "chosen_address": s.chosen_address, "ui_note": s.ui_note,
            "bundle": s.bundle, "remember_delivery": s.remember_delivery, "recommendations": s.recommendations, "quick_offer_keys": s.quick_offer_keys,
            "selected_offer": s.selected_offer, "receipts": s.receipts}


def load_session(d: dict) -> Session:
    return Session(user_id=d.get("user_id", "u_demo"), messages=d.get("llm", []), trace_id=d.get("trace_id"), intent=d.get("intent"), quotes=d.get("quotes", {}),
                   carts=d.get("carts", {}), payment=d.get("payment"), pending=d.get("pending"),
                   events=d.get("events", []), receipts=d.get("receipts", []),
                   selected_offer=tuple(d["selected_offer"]) if d.get("selected_offer") else None,
                   products={(m, sku): p for m, sku, p in d.get("products", [])},
                   blocked={(m, sku) for m, sku in d.get("blocked", [])},
                   chosen_address=d.get("chosen_address"), ui_note=d.get("ui_note"), bundle=d.get("bundle"),
                   remember_delivery=d.get("remember_delivery", True), recommendations=d.get("recommendations", []), quick_offer_keys=[tuple(k) for k in d.get("quick_offer_keys", [])])


def chat_status(s: Session) -> str:
    """paid | waiting | cancelled | open"""
    if s.payment and s.payment.get("status") in ORDER_DONE:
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

def select_chat(user_id: str, chat_id: str) -> None:
    """საუბრის აქტიური არჩევანი; ცარიელი საუბარი ისტორიაში არ ემატება."""
    with db.connect() as conn:
        conn.execute("INSERT INTO active_chats (user_id, chat_id) VALUES (?, ?) "
                     "ON CONFLICT(user_id) DO UPDATE SET chat_id = excluded.chat_id", (user_id, chat_id))


def active_chat_id(user_id: str) -> str | None:
    with db.connect() as conn:
        row = conn.execute("SELECT chat_id FROM active_chats WHERE user_id = ?", (user_id,)).fetchone()
    return row["chat_id"] if row else None


def save(user_id: str, chat_id: str, messages: list[tuple[str, str]], s: Session) -> None:
    """საუბრის და მისი მანდატების შენახვა (ან განახლება). ცარიელ საუბარს არ ვინახავთ."""
    if not messages:
        return
    now = db.now()
    with db.connect() as conn:
        owner = conn.execute("SELECT user_id FROM chats WHERE id = ?", (chat_id,)).fetchone()
        if owner is not None and owner["user_id"] != user_id:
            raise PermissionError("ეს საუბარი სხვა მომხმარებელს ეკუთვნის")
        conn.execute(
            "INSERT INTO chats (id, user_id, title, status, created_at, updated_at, messages, session) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET title = excluded.title, "
            "status = excluded.status, updated_at = excluded.updated_at, messages = excluded.messages, "
            "session = excluded.session",
            (chat_id, user_id, title_of(messages), chat_status(s), now, now, _dumps(messages),
             _dumps(dump_session(s))))
        conn.execute("INSERT OR IGNORE INTO active_chats (user_id, chat_id) VALUES (?, ?)", (user_id, chat_id))
        docs = ([("intent", s.intent)] if s.intent else []) + [("cart", c) for c in s.carts.values()]
        for kind, doc in docs:
            conn.execute(
                "INSERT INTO mandates (id, chat_id, kind, created_at, updated_at, doc) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET updated_at = excluded.updated_at, doc = excluded.doc",
                (doc["id"], chat_id, kind, str(doc.get("created_at") or now), now, _dumps(doc)))


def delete_chat(user_id: str, chat_id: str) -> bool:
    """საუბარი და მისი მანდატების ასლები. False: ასეთი საუბარი ამ მომხმარებელს არ აქვს."""
    with db.connect() as conn:
        return conn.execute("DELETE FROM chats WHERE id = ? AND user_id = ?", (chat_id, user_id)).rowcount > 0


def delete_all_chats(user_id: str) -> int:
    with db.connect() as conn:
        return conn.execute("DELETE FROM chats WHERE user_id = ?", (user_id,)).rowcount


# ---------- წაკითხვა ----------

def list_chats(user_id: str, limit: int = 30) -> list[ChatRow]:
    with db.connect() as conn:
        rows = conn.execute("SELECT id, title, status, updated_at FROM chats WHERE user_id = ? "
                            "ORDER BY updated_at DESC, rowid DESC LIMIT ?", (user_id, limit)).fetchall()
    return [ChatRow(**dict(r)) for r in rows]


def latest_chat(user_id: str) -> ChatRow | None:
    rows = list_chats(user_id, limit=1)
    return rows[0] if rows else None


def get_chat(user_id: str, chat_id: str) -> SavedChat | None:
    with db.connect() as conn:
        r = conn.execute("SELECT id, title, updated_at, messages, session FROM chats WHERE id = ? AND user_id = ?",
                         (chat_id, user_id)).fetchone()
    if r is None:
        return None
    return SavedChat(id=r["id"], title=r["title"], updated_at=r["updated_at"],
                     messages=[(role, text) for role, text in json.loads(r["messages"])],
                     session=load_session(json.loads(r["session"])))


def export(user_id: str) -> dict:
    """„ჩემი მონაცემები": ყველა საუბარი და მანდატის ასლი, რაც ამ მომხმარებელზე ინახება (ჩამოსატვირთად)."""
    with db.connect() as conn:
        chats = conn.execute("SELECT id, title, status, created_at, updated_at, messages FROM chats "
                             "WHERE user_id = ? ORDER BY created_at", (user_id,)).fetchall()
        mandates = conn.execute("SELECT m.chat_id, m.kind, m.doc FROM mandates m JOIN chats c ON c.id = m.chat_id "
                                "WHERE c.user_id = ? ORDER BY m.created_at", (user_id,)).fetchall()
    return {"chats": [{**{k: r[k] for k in ("id", "title", "status", "created_at", "updated_at")},
                       "messages": json.loads(r["messages"])} for r in chats],
            "mandates": [{"chat_id": r["chat_id"], "kind": r["kind"], "doc": json.loads(r["doc"])} for r in mandates]}


def confirmed_mandates(user_id: str) -> list[MandateRecord]:
    """მომხმარებლის მიერ დადასტურებული მიზნები (approved_by შევსებულია), ახლები ზემოთ."""
    with db.connect() as conn:
        intents = conn.execute(
            "SELECT m.doc, m.chat_id, c.title, c.session FROM mandates m JOIN chats c ON c.id = m.chat_id "
            "WHERE m.kind = 'intent' AND c.user_id = ? ORDER BY m.created_at DESC", (user_id,)).fetchall()
        carts = conn.execute("SELECT m.doc FROM mandates m JOIN chats c ON c.id = m.chat_id "
                             "WHERE m.kind = 'cart' AND c.user_id = ? ORDER BY m.created_at", (user_id,)).fetchall()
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
