"""UI-ის SQLite ბაზა: კავშირი, ყველა ცხრილის სქემა ერთ ადგილას და ძველი ბაზის განახლება.

ფაილი: AGENT_GUARD_DB (ნაგულისხმევად data/agent_guard.db, data/ .gitignore-შია).
ცხრილებს იყენებენ: auth.py (users, sessions), history.py (chats, mandates), stores.py (stores, user_stores),
addresses.py (addresses), store_accounts.py (store_accounts), payment_methods.py (demo_payment_methods),
personal_data.py (agent_preferences, subscription_records).
პაროლი ღია ტექსტად არსად ინახება (მხოლოდ scrypt-ის ჰეში), სესიის token-იც მხოლოდ ჰეშად.

სქემის ვერსია ბაზაშივეა (PRAGMA user_version). ცხრილის შეცვლისას: TABLES-ში ახალი სახე, VERSION + 1 და
_upgrade-ში ერთი ნაბიჯი. ახალი ცხრილი ან ინდექსი თავისით ემატება (CREATE … IF NOT EXISTS).
"""
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from common import config

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "agent_guard.db"
VERSION = 9

TABLES = {
    "users": """(
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,   -- პატარა ასოებით
    password_hash TEXT NOT NULL,          -- scrypt$n$r$p$salt$hash
    created_at    TEXT NOT NULL
)""",
    "devnet_wallets": """(
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    public_key TEXT NOT NULL
)""",
    "sessions": """(
    token_hash TEXT PRIMARY KEY,          -- sha256(token); თავად token მხოლოდ ბრაუზერის cookie-შია
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
)""",
    "chats": """(
    id         TEXT PRIMARY KEY,
    user_id    TEXT REFERENCES users(id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    status     TEXT NOT NULL,             -- open | waiting | paid | cancelled
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    messages   TEXT NOT NULL,             -- JSON [[role, text], ...]: ის, რაც ჩატში ჩანს
    session    TEXT NOT NULL              -- JSON: Session-ის ასლი LLM-ის შეტყობინებებით (გაგრძელებისთვის)
)""",
    "active_chats": """(
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    chat_id TEXT NOT NULL
)""",
    "mandates": """(
    id         TEXT PRIMARY KEY,
    chat_id    TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,             -- intent | cart
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    doc        TEXT NOT NULL              -- ხელმოწერილი მანდატი JSON-ად
)""",
    "stores": """(
    id         TEXT PRIMARY KEY,          -- რეესტრის id (store_a…) ან მომხმარებლის დამატებულის usr_…
    name_ka    TEXT NOT NULL,
    website    TEXT NOT NULL,             -- დომენი პატარა ასოებით, www-ის გარეშე
    status     TEXT NOT NULL,             -- active: აგენტი ყიდულობს | pending: ინტეგრაციას ელოდება
    source     TEXT NOT NULL,             -- system: common/merchants.py | user: მომხმარებელმა დაამატა
    added_by   TEXT REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
)""",
    "user_stores": """(
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    store_id   TEXT NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    trusted    INTEGER NOT NULL,          -- 1: სანდოა, 0: მომხმარებელმა ამოიღო (ხელახლა აღარ ემატება)
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, store_id)
)""",
    "removed_stores": """(
    user_id  TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    store_id TEXT NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, store_id)
)""",
    "addresses": """(
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_ka TEXT NOT NULL,
    phone        TEXT NOT NULL,
    city         TEXT NOT NULL,
    address_ka   TEXT NOT NULL,
    note_ka      TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    last_used_at TEXT NOT NULL            -- ბოლოს დადასტურებულ მიზანში: სიაში ზემოთ ეს ჩანს
)""",
    "store_accounts": """(
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    merchant_id TEXT NOT NULL,            -- common/merchants.py (needs_account=True), მაგ. store_main
    browser_link INTEGER NOT NULL DEFAULT 0,
    token_enc   TEXT NOT NULL,            -- მაღაზიის სესია, დაშიფრული (Fernet). პაროლს არ ვინახავთ
    label       TEXT NOT NULL,            -- „ნინო · n***@mail.ge": UI-სთვის
    linked_at   TEXT NOT NULL,
    PRIMARY KEY (user_id, merchant_id)
)""",
    "demo_payment_methods": """(
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    profile_id TEXT NOT NULL,             -- მხოლოდ ui/payment_methods.py-ის სატესტო პროფილის ID
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    linked_at  TEXT NOT NULL,
    PRIMARY KEY (user_id, profile_id)
)""",
    "agent_preferences": """(
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic      TEXT NOT NULL,
    details_ka TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, topic)
)""",
    "subscription_records": """(
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL CHECK (kind IN ('membership', 'product')),
    name_ka     TEXT NOT NULL,
    product_ka  TEXT NOT NULL DEFAULT '',
    price_minor INTEGER CHECK (price_minor IS NULL OR price_minor >= 0),
    interval    TEXT NOT NULL CHECK (interval IN ('weekly', 'monthly', 'quarterly', 'yearly', 'custom')),
    details_ka  TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
)""",
}
INDEXES = [
    "CREATE INDEX IF NOT EXISTS chats_by_user ON chats(user_id, updated_at)",
    "CREATE INDEX IF NOT EXISTS mandates_by_chat ON mandates(chat_id)",
    "CREATE INDEX IF NOT EXISTS stores_by_website ON stores(website)",
    "CREATE INDEX IF NOT EXISTS addresses_by_user ON addresses(user_id, last_used_at)",
    ("CREATE UNIQUE INDEX IF NOT EXISTS one_default_demo_card_per_user "
     "ON demo_payment_methods(user_id) WHERE is_default = 1"),
    ("CREATE INDEX IF NOT EXISTS subscription_records_by_user "
     "ON subscription_records(user_id, updated_at)"),
]


def path() -> Path:
    return Path(config.env("AGENT_GUARD_DB", str(DEFAULT_DB)))


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _rebuild(conn: sqlite3.Connection, name: str) -> None:
    """ცხრილი TABLES-ის ახალი სახით, მონაცემები ინახება (საერთო სვეტები). SQLite-ის რეკომენდებული წესი:
    ახალი ცხრილი → კოპირება → ძველის წაშლა → სახელის გადარქმევა (foreign_keys ამ დროს გამორთულია)."""
    old = [r[1] for r in conn.execute(f"PRAGMA table_info({name})")]
    conn.execute(f"CREATE TABLE _new_{name} {TABLES[name]}")
    new = [r[1] for r in conn.execute(f"PRAGMA table_info(_new_{name})")]
    cols = ", ".join(c for c in new if c in old)
    conn.execute(f"INSERT INTO _new_{name} ({cols}) SELECT {cols} FROM {name}")
    conn.execute(f"DROP TABLE {name}")
    conn.execute(f"ALTER TABLE _new_{name} RENAME TO {name}")


def _upgrade(conn: sqlite3.Connection) -> None:
    """ახალი ბაზა → ყველა ცხრილი; ძველი → ნაბიჯ-ნაბიჯ VERSION-მდე. foreign_keys აქ ჯერ გამორთულია."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= VERSION:
        return
    with conn:
        conn.execute("BEGIN")  # DDL-იც ერთ ტრანზაქციაში: შეცდომისას ბაზა ძველ მდგომარეობაში რჩება
        existing = _tables(conn)
        if version < 1 and "chats" in existing:
            # 0 → 1 (dc547f3-ის ბაზა): chats-ს მფლობელი არ ჰქონდა, mandates-ს ON DELETE CASCADE.
            # მფლობელის გარეშე ძველი საუბრები რჩება, მაგრამ არავის უჩანს.
            _rebuild(conn, "chats")
            if "mandates" in existing:
                _rebuild(conn, "mandates")
        if version < 8 and "store_accounts" in existing:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(store_accounts)")}
            if "browser_link" not in columns:
                conn.execute("ALTER TABLE store_accounts ADD COLUMN browser_link INTEGER NOT NULL DEFAULT 0")
        # 1 → 2: addresses; 2 → 3: store_accounts; 3 → 4: demo_payment_methods; 4 → 5: preferences/subscriptions.
        # 5 → 6: removed_stores; 6 → 7: active_chats. ქვემოთ CREATE … IF NOT EXISTS ქმნის ახალ ცხრილებსა და ინდექსებს.
        for name, ddl in TABLES.items():
            conn.execute(f"CREATE TABLE IF NOT EXISTS {name} {ddl}")
        for sql in INDEXES:
            conn.execute(sql)
        broken = conn.execute("PRAGMA foreign_key_check").fetchall()
        if broken:
            raise sqlite3.IntegrityError(f"ბაზის განახლება ვერ მოხერხდა: {len(broken)} არასწორი კავშირი")
        conn.execute(f"PRAGMA user_version = {VERSION}")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """ერთი ტრანზაქცია: ბოლოს commit, შეცდომისას rollback."""
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    try:
        _upgrade(conn)
        conn.execute("PRAGMA foreign_keys = ON")  # ON DELETE CASCADE: ანგარიშის წაშლა შლის მის ყველაფერს
        with conn:
            yield conn
    finally:
        conn.close()


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
