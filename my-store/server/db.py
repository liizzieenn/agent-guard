"""SQLite მონაცემთა ბაზა: სქემა, კავშირი და საწყისი პროდუქტები.

ფული ყველგან ინახება თეთრებში (მთელი რიცხვი): 85 ₾ = 8500.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT UNIQUE,
    phone         TEXT UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'customer' CHECK (role IN ('customer', 'admin')),
    created_at    TEXT NOT NULL,
    CHECK (email IS NOT NULL OR phone IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    category    TEXT NOT NULL,
    price_minor INTEGER NOT NULL CHECK (price_minor > 0),
    description TEXT NOT NULL DEFAULT '',
    is_active   INTEGER NOT NULL DEFAULT 1,
    stock       INTEGER CHECK (stock IS NULL OR stock >= 0),  -- NULL = მარაგი არ აღირიცხება
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS product_images (
    id         INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    path       TEXT NOT NULL,
    position   INTEGER NOT NULL DEFAULT 0
);

-- აქციები. kind:
--   percent : პროცენტული ფასდაკლება (percent)
--   fixed   : ყოველ ცალზე ფიქსირებული ფასდაკლება (amount_minor)
--   bundle  : "N+M": ყოველ buy_quantity ცალზე free_quantity ცალი უფასოა (2+1 => 2, 1)
-- მოქმედების არე: product_id ან category, ან ორივე NULL = მთელი მაღაზია.
CREATE TABLE IF NOT EXISTS promotions (
    id             INTEGER PRIMARY KEY,
    title          TEXT NOT NULL,
    kind           TEXT NOT NULL CHECK (kind IN ('percent', 'fixed', 'bundle')),
    percent        INTEGER,
    amount_minor   INTEGER,
    buy_quantity   INTEGER,
    free_quantity  INTEGER,
    product_id     INTEGER REFERENCES products(id) ON DELETE CASCADE,
    category       TEXT,
    starts_at      TEXT,
    ends_at        TEXT,
    is_active      INTEGER NOT NULL DEFAULT 1,
    members_only   INTEGER NOT NULL DEFAULT 0,  -- 1 = მხოლოდ გამომწერებისთვის
    created_at     TEXT NOT NULL
);

-- status: awaiting_payment | new | confirmed | delivering | delivered | cancelled
-- payment_status: unpaid | pending | paid | failed | partially_refunded | refunded
CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY,
    number          INTEGER NOT NULL UNIQUE,
    user_id         INTEGER NOT NULL REFERENCES users(id),
    status          TEXT NOT NULL,
    payment_method  TEXT NOT NULL CHECK (payment_method IN ('cash', 'card', 'solana')),
    payment_status  TEXT NOT NULL,
    subtotal_minor  INTEGER NOT NULL,
    discount_minor  INTEGER NOT NULL DEFAULT 0,
    delivery_fee_minor INTEGER NOT NULL DEFAULT 0,
    member_order    INTEGER NOT NULL DEFAULT 0,  -- შეკვეთისას გამომწერი იყო
    total_minor     INTEGER NOT NULL,
    refunded_minor  INTEGER NOT NULL DEFAULT 0,
    customer_name   TEXT NOT NULL,
    phone           TEXT NOT NULL,
    city            TEXT NOT NULL,
    street          TEXT NOT NULL,
    house_number    TEXT NOT NULL,
    address_details TEXT NOT NULL DEFAULT '',
    door_code       TEXT NOT NULL DEFAULT '',
    lat             REAL,
    lng             REAL,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    delivered_at    TEXT
);
CREATE INDEX IF NOT EXISTS orders_user ON orders(user_id);

-- ხაზის ფასი შეკვეთის მომენტისთვის "იყინება": პროდუქტის ფასის შეცვლა ძველ შეკვეთას არ ცვლის.
CREATE TABLE IF NOT EXISTS order_items (
    id               INTEGER PRIMARY KEY,
    order_id         INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id       INTEGER REFERENCES products(id) ON DELETE SET NULL,
    name             TEXT NOT NULL,
    unit_price_minor INTEGER NOT NULL,
    quantity         INTEGER NOT NULL CHECK (quantity > 0),
    discount_minor   INTEGER NOT NULL DEFAULT 0,
    total_minor      INTEGER NOT NULL,
    promotion_title  TEXT,
    refunded_quantity INTEGER NOT NULL DEFAULT 0
);

-- ერთი შეკვეთის ბარათით გადახდის მცდელობები (TBC payId)
CREATE TABLE IF NOT EXISTS payments (
    id            INTEGER PRIMARY KEY,
    order_id      INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    provider      TEXT NOT NULL,
    pay_id        TEXT NOT NULL UNIQUE,
    amount_minor  INTEGER NOT NULL,
    status        TEXT NOT NULL,
    result_code   TEXT,
    approval_url  TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

-- status: requested | approved | rejected | refunded | failed
CREATE TABLE IF NOT EXISTS refund_requests (
    id            INTEGER PRIMARY KEY,
    order_id      INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    reason        TEXT NOT NULL,
    amount_minor  INTEGER NOT NULL,
    items_json    TEXT NOT NULL,
    status        TEXT NOT NULL,
    admin_note    TEXT NOT NULL DEFAULT '',
    error         TEXT,
    created_at    TEXT NOT NULL,
    resolved_at   TEXT
);

-- ადმინის პარამეტრები (მიტანის ფასი, გამოწერის ფასი...), key -> value
CREATE TABLE IF NOT EXISTS store_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- გამოწერა: ერთ მომხმარებელს ერთი ჩანაწერი.
-- status: pending (პირველი გადახდის მოლოდინში) | active | past_due (განახლება ვერ ჩამოიჭრა) | expired
-- auto_renew = 0: მომხმარებელმა გააუქმა, უპირატესობები რჩება current_period_end-მდე.
CREATE TABLE IF NOT EXISTS subscriptions (
    id                   INTEGER PRIMARY KEY,
    user_id              INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    status               TEXT NOT NULL,
    price_minor          INTEGER NOT NULL,
    auto_renew           INTEGER NOT NULL DEFAULT 1,
    current_period_start TEXT,
    current_period_end   TEXT,
    rec_id               TEXT,           -- TBC-ში შენახული ბარათი (თავად ბარათის ნომერი ჩვენთან არ ინახება)
    card_mask            TEXT,
    last_attempt_at      TEXT,
    last_error           TEXT,
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL
);

-- გამოწერის ყოველი ჩამოჭრა (პირველი ბარათით, შემდეგ ავტომატური)
CREATE TABLE IF NOT EXISTS subscription_payments (
    id              INTEGER PRIMARY KEY,
    subscription_id INTEGER NOT NULL REFERENCES subscriptions(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL CHECK (kind IN ('initial', 'renewal')),
    provider        TEXT NOT NULL,
    pay_id          TEXT NOT NULL UNIQUE,
    amount_minor    INTEGER NOT NULL,
    refunded_minor  INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL,
    result_code     TEXT,
    approval_url    TEXT,
    applied         INTEGER NOT NULL DEFAULT 0,  -- პერიოდი უკვე გაგრძელდა ამ გადახდით
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
"""

# ძველ ბაზაში ახალი სვეტები (CREATE TABLE IF NOT EXISTS არსებულ ცხრილს არ ცვლის)
MIGRATIONS = [
    ("promotions", "members_only", "INTEGER NOT NULL DEFAULT 0"),
    ("orders", "delivery_fee_minor", "INTEGER NOT NULL DEFAULT 0"),
    ("orders", "member_order", "INTEGER NOT NULL DEFAULT 0"),
    ("payments", "payer", "TEXT"),          # Solana: გადამხდელის საფულე (დაბრუნება აქ მიდის)
    ("payments", "lamports", "INTEGER"),    # Solana: გადახდილი lamports
    ("products", "stock", "INTEGER"),       # მარაგი ცალებში; NULL = არ აღირიცხება (შეუზღუდავი)
]

DEFAULT_SETTINGS = {
    "delivery_fee_minor": "500",          # 5 ₾
    "free_delivery_from_minor": "0",      # 0 = ყველასთვის უფასო მიტანის ზღვარი გამორთულია
    "subscription_enabled": "1",
    "subscription_price_minor": "999",    # 9.99 ₾ / თვე
    "delivery_days": "2",
    "return_days": "14",                  # ნივთის დაბრუნება მიღებიდან N დღეში; 0 = დაბრუნება არ ხდება
    "solana_enabled": "0",                # Solana devnet-ით გადახდა (სატესტო ქსელი)
    "solana_lamports_per_gel": "100000",  # დემოს კურსი: 100 000 lamports = 0.0001 SOL ერთ ლარზე                 # მიტანის ვადა დღეებში (აგენტიც და მყიდველიც ხედავს)
    "seller_name": "ყველაფერი",           # ინვოისზე გამყიდველის სახელი (ადმინიდან იცვლება)
}

SEED_PRODUCTS = [
    ("MacBook Pro", "ტექნიკა", 520000,
     "ნაცრისფერი MacBook Pro დიდი ეკრანით და განათებული კლავიატურით. ზუსტი მახასიათებლები დააზუსტეთ გამყიდველთან.",
     ["images/products/macbook-pro-1.jpg", "images/products/macbook-pro-2.jpg"]),
    ("ჰაკათონის ჰუდი", "ტანსაცმელი", 8500,
     "შავი ჰუდი ლურჯ-მწვანე წარწერით I prompt therefore, I am. ახალია, ცელოფანშია შეფუთული.",
     ["images/products/hoodie-1.jpg", "images/products/hoodie-2.jpg", "images/products/hoodie-3.jpg"]),
    ("თერმოსი", "აქსესუარები", 3500,
     "შავი მეტალის ბოთლი კარაბინით. აქვს UG-ის ლოგო და თბილისის ფერადი ილუსტრაცია.",
     ["images/products/thermos-1.jpg"]),
    ("ჩანთა", "აქსესუარები", 2000,
     "თეთრი ბამბის ჩანთა წითელი ქართული წარწერით. მოსახერხებელია წიგნებისა და ყოველდღიური ნივთებისთვის.",
     ["images/products/tote-bag-1.jpg"]),
    ("ბლოკნოტი", "საკანცელარიო", 1500,
     "შავი ყდის ბლოკნოტი პიქსელური დიზაინით და წარწერით I prompt therefore, I am.",
     ["images/products/notebook-1.jpg", "images/products/notebook-2.jpg"]),
    ("კალამი", "საკანცელარიო", 300,
     "თეთრი ავტომატური კალამი TBC Tech-ის ლოგოთი.",
     ["images/products/pen-1.jpg"]),
]


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


class transaction:
    """with transaction(conn): ... — ყველაფერი ერთად ინახება ან არაფერი."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> None:
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")


def _widen_payment_methods(conn: sqlite3.Connection) -> None:
    """ძველ ბაზაში orders.payment_method მხოლოდ cash/card-ს უშვებდა. SQLite-ში CHECK-ის შეცვლა ცხრილის
    ხელახლა აწყობით ხდება (SQLite-ის დოკუმენტაციის 12-ნაბიჯიანი წესით): მონაცემები სრულად გადადის."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'orders'").fetchone()
    if not row or "'solana'" in row["sql"]:
        return
    create = re.search(r"CREATE TABLE IF NOT EXISTS orders \(.*?\n\);", SCHEMA, re.S).group(0)
    columns = ", ".join(r["name"] for r in conn.execute("PRAGMA table_info(orders)"))
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(create.replace("IF NOT EXISTS orders", "orders_new"))
        conn.execute(f"INSERT INTO orders_new ({columns}) SELECT {columns} FROM orders")
        conn.execute("DROP TABLE orders")
        conn.execute("ALTER TABLE orders_new RENAME TO orders")
        conn.execute("CREATE INDEX IF NOT EXISTS orders_user ON orders(user_id)")
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise sqlite3.IntegrityError("foreign key check failed while widening orders.payment_method")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def init_db(path: Path) -> None:
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        for table, column, definition in MIGRATIONS:
            columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            if column not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        _widen_payment_methods(conn)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(orders)")}
        if "expected_solana_payer" not in columns:
            conn.execute("ALTER TABLE orders ADD COLUMN expected_solana_payer TEXT")
        conn.execute("UPDATE products SET name = 'თერმოსი' WHERE name = 'ტერმოსი'")  # ძველი ბაზის შეცდომა
        conn.executemany("INSERT OR IGNORE INTO store_settings (key, value) VALUES (?, ?)",
                         list(DEFAULT_SETTINGS.items()))
        if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            with transaction(conn):
                for name, category, price, description, images in SEED_PRODUCTS:
                    ts = now_iso()
                    product_id = conn.execute(
                        "INSERT INTO products (name, category, price_minor, description, created_at, updated_at)"
                        " VALUES (?, ?, ?, ?, ?, ?)", (name, category, price, description, ts, ts)).lastrowid
                    conn.executemany(
                        "INSERT INTO product_images (product_id, path, position) VALUES (?, ?, ?)",
                        [(product_id, image, i) for i, image in enumerate(images)])
    finally:
        conn.close()
