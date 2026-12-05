"""სანდო მაღაზიები: რომელ მაღაზიებში შეუძლია აგენტს ყიდვა ამ მომხმარებლისთვის (ცხრილები: ui/db.py).

  stores       ყველა ცნობილი მაღაზია. system: რეესტრიდან (common/merchants.py), აგენტი მათში ყიდულობს (active).
               user: მომხმარებელმა საიტის მისამართით დაამატა. ინტეგრაციამდე (MCP) აგენტი იქ ვერ იყიდის (pending),
               ასეთ მაღაზიას მხოლოდ ის მომხმარებელი ხედავს, ვინც დაამატა.
  user_stores  ვინ რომელს ენდობა. ახალ მომხმარებელს რეესტრის default_trusted მაღაზიები ავტომატურად ემატება,
               დანარჩენს აგენტი სთავაზობს (agent/loop.py: discover_stores → suggest_store → UI-ის ღილაკი).

აგენტის მიზანში (allowed_merchants) მხოლოდ trusted_ids() ხვდება. Mandate service-იც ამოწმებს, რომ ყველა
მაღაზია რეესტრშია (MERCHANT_UNKNOWN), Firewall კი, რომ კალათის მაღაზია მიზანშია (MERCHANT_NOT_ALLOWED).
"""
import re
import secrets
import sqlite3
from dataclasses import dataclass

from common.merchants import MERCHANTS
from ui import db

DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9-]+\.)+[a-z]{2,}$")


class StoreError(ValueError):
    """მომხმარებლისთვის გასაგები ქართული შეტყობინებით."""


@dataclass(frozen=True)
class Store:
    id: str
    name_ka: str
    website: str
    status: str      # active | pending
    source: str      # system | user
    trusted: bool
    mine: bool       # ეს მომხმარებელმა დაამატა (შეუძლია წაშლა)


def normalize(website: str) -> str:
    """„https://www.Shop.ge/kids?x=1" → „shop.ge". არასწორზე StoreError."""
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", website.strip().lower())
    host = re.split(r"[/?#:]", host, maxsplit=1)[0].removeprefix("www.").rstrip(".")
    if not DOMAIN.match(host):
        raise StoreError("საიტის მისამართი არასწორია. მაგალითად: shop.ge")
    return host


def _sync(conn: sqlite3.Connection, user_id: str) -> None:
    """რეესტრი → stores, და ამ მომხმარებლის ნაგულისხმევი სანდოები (უკვე არსებულ არჩევანს არ ეხება)."""
    now = db.now()
    for mid, m in MERCHANTS.items():
        conn.execute("INSERT INTO stores (id, name_ka, website, status, source, added_by, created_at) "
                     "VALUES (?, ?, ?, 'active', 'system', NULL, ?) ON CONFLICT(id) DO UPDATE SET "
                     "name_ka = excluded.name_ka, website = excluded.website, status = 'active'",
                     (mid, m["name_ka"], m["website"], now))
        conn.execute("INSERT OR IGNORE INTO user_stores (user_id, store_id, trusted, updated_at) VALUES (?, ?, ?, ?)",
                     (user_id, mid, int(m.get("default_trusted", False)), now))


def _visible(conn: sqlite3.Connection, user_id: str, store_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM stores WHERE id = ? AND (source = 'system' OR added_by = ?)",
                        (store_id, user_id)).fetchone()


def _set(conn: sqlite3.Connection, user_id: str, store_id: str, trusted: bool) -> None:
    conn.execute("INSERT INTO user_stores (user_id, store_id, trusted, updated_at) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(user_id, store_id) DO UPDATE SET trusted = excluded.trusted, "
                 "updated_at = excluded.updated_at", (user_id, store_id, int(trusted), db.now()))


# ---------- წაკითხვა ----------

def for_user(user_id: str) -> list[Store]:
    """რეესტრის მაღაზიები და ამ მომხმარებლის დამატებულები: ჯერ სანდოები, მერე აქტიურები, მერე სახელით."""
    with db.connect() as conn:
        _sync(conn, user_id)
        rows = conn.execute(
            "SELECT s.*, COALESCE(us.trusted, 0) AS trusted FROM stores s "
            "LEFT JOIN user_stores us ON us.store_id = s.id AND us.user_id = ? "
            "WHERE s.source = 'system' OR s.added_by = ?", (user_id, user_id)).fetchall()
    out = [Store(id=r["id"], name_ka=r["name_ka"], website=r["website"], status=r["status"], source=r["source"],
                 trusted=bool(r["trusted"]), mine=r["added_by"] == user_id) for r in rows]
    return sorted(out, key=lambda s: (not s.trusted, s.status != "active", s.name_ka))


def trusted_ids(user_id: str) -> list[str]:
    """აგენტისთვის: სანდო და აქტიური (ინტეგრირებული) მაღაზიები, რეესტრის რიგით."""
    ids = {s.id for s in for_user(user_id) if s.trusted and s.status == "active"}
    return [mid for mid in MERCHANTS if mid in ids]


# ---------- ცვლილება ----------

def set_trusted(user_id: str, store_id: str, trusted: bool) -> None:
    with db.connect() as conn:
        _sync(conn, user_id)
        if _visible(conn, user_id, store_id) is None:
            raise StoreError("ასეთი მაღაზია ვერ მოიძებნა.")
        _set(conn, user_id, store_id, trusted)


def add(user_id: str, name_ka: str, website: str) -> Store:
    """მაღაზიის დამატება საიტით. თუ საიტი უკვე ცნობილია (რეესტრში ან ამ მომხმარებელთან), ის ხდება სანდო;
    თუ არა, იქმნება ახალი pending ჩანაწერი: ინტეგრაციამდე აგენტი იქ ვერ იყიდის."""
    host = normalize(website)
    name_ka = name_ka.strip()
    with db.connect() as conn:
        _sync(conn, user_id)
        row = conn.execute("SELECT id FROM stores WHERE website = ? AND (source = 'system' OR added_by = ?) "
                           "ORDER BY source = 'system' DESC LIMIT 1", (host, user_id)).fetchone()
        if row is not None:
            store_id = row["id"]
        else:
            if len(name_ka) < 2:
                raise StoreError("მაღაზიის სახელი მინიმუმ 2 ასო უნდა იყოს.")
            store_id = "usr_" + secrets.token_hex(6)
            conn.execute("INSERT INTO stores (id, name_ka, website, status, source, added_by, created_at) "
                         "VALUES (?, ?, ?, 'pending', 'user', ?, ?)", (store_id, name_ka, host, user_id, db.now()))
        _set(conn, user_id, store_id, True)
    return next(s for s in for_user(user_id) if s.id == store_id)


def remove(user_id: str, store_id: str) -> bool:
    """მხოლოდ საკუთარი დამატებული მაღაზია (რეესტრისას ვერ წაშლი, მხოლოდ სანდოებიდან ამოიღებ)."""
    with db.connect() as conn:
        return conn.execute("DELETE FROM stores WHERE id = ? AND source = 'user' AND added_by = ?",
                            (store_id, user_id)).rowcount > 0
