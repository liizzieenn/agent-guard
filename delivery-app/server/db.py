"""SQLite ბაზა: სქემა და საწყისი მონაცემები (გამოგონილი ადგილები და მძღოლები)."""
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, identifier TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS venues (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, cuisine TEXT NOT NULL,
    district TEXT NOT NULL, emoji TEXT NOT NULL, prep_minutes INTEGER NOT NULL,
    min_order_minor INTEGER NOT NULL, rating REAL NOT NULL, is_open INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS menu_items (
    id INTEGER PRIMARY KEY, venue_id INTEGER NOT NULL REFERENCES venues(id), name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '', section TEXT NOT NULL, price_minor INTEGER NOT NULL,
    is_available INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS food_orders (
    id INTEGER PRIMARY KEY, number TEXT NOT NULL UNIQUE, user_id INTEGER NOT NULL REFERENCES users(id),
    venue_id INTEGER NOT NULL REFERENCES venues(id), district TEXT NOT NULL, street TEXT NOT NULL,
    phone TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', subtotal_minor INTEGER NOT NULL,
    delivery_fee_minor INTEGER NOT NULL, total_minor INTEGER NOT NULL, payment_method TEXT NOT NULL,
    payment_status TEXT NOT NULL, card_last4 TEXT, status TEXT NOT NULL, status_at TEXT NOT NULL,
    auto INTEGER NOT NULL DEFAULT 1, eta_minutes INTEGER NOT NULL, created_at TEXT NOT NULL,
    customer_name TEXT NOT NULL DEFAULT '', city TEXT NOT NULL DEFAULT 'თბილისი', house_number TEXT NOT NULL DEFAULT '',
    address_details TEXT NOT NULL DEFAULT '', door_code TEXT NOT NULL DEFAULT '', lat REAL, lng REAL);
CREATE TABLE IF NOT EXISTS food_order_items (
    id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES food_orders(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL, name TEXT NOT NULL, unit_price_minor INTEGER NOT NULL, quantity INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS drivers (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, car TEXT NOT NULL, plate TEXT NOT NULL,
    ride_class TEXT NOT NULL, rating REAL NOT NULL);
CREATE TABLE IF NOT EXISTS rides (
    id INTEGER PRIMARY KEY, number TEXT NOT NULL UNIQUE, user_id INTEGER NOT NULL REFERENCES users(id),
    ride_class TEXT NOT NULL, from_district TEXT NOT NULL, from_street TEXT NOT NULL,
    to_district TEXT NOT NULL, to_street TEXT NOT NULL, distance_km REAL NOT NULL, minutes INTEGER NOT NULL,
    fare_minor INTEGER NOT NULL, payment_method TEXT NOT NULL, payment_status TEXT NOT NULL,
    card_last4 TEXT, driver_id INTEGER REFERENCES drivers(id), status TEXT NOT NULL, status_at TEXT NOT NULL,
    auto INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL,
    from_lat REAL, from_lng REAL, to_lat REAL, to_lng REAL, note TEXT NOT NULL DEFAULT '');
"""

ADDED_COLUMNS = {  # food_orders: მისამართი „ყველაფრის“ ფორმით
    "customer_name": "TEXT NOT NULL DEFAULT ''", "city": "TEXT NOT NULL DEFAULT 'თბილისი'",
    "house_number": "TEXT NOT NULL DEFAULT ''", "address_details": "TEXT NOT NULL DEFAULT ''",
    "door_code": "TEXT NOT NULL DEFAULT ''", "lat": "REAL", "lng": "REAL",
}
RIDE_ADDED_COLUMNS = {  # rides: წერტილები რუკიდან და კომენტარი მძღოლს
    "from_lat": "REAL", "from_lng": "REAL", "to_lat": "REAL", "to_lng": "REAL", "note": "TEXT NOT NULL DEFAULT ''",
}

# (სახელი, ტიპი, სამზარეულო, უბანი, emoji, მომზადება წთ, მინ. შეკვეთა, რეიტინგი, მენიუ[(სექცია, სახელი, აღწერა, ფასი)])
VENUES = [
    ("სახლური ხინკალი", "restaurant", "ქართული", "ვაკე", "🥟", 20, 1500, 4.8, [
        ("ხინკალი", "ხინკალი ქალაქური", "საქონლის და ღორის ხორცი, 1 ცალი", 120),
        ("ხინკალი", "ხინკალი სოკოთი", "1 ცალი", 110),
        ("ცხელი კერძები", "მწვადი ღორის", "300 გ, ხახვით", 1800),
        ("ცხელი კერძები", "ოჯახური", "კარტოფილი, ხორცი, ხახვი", 1600),
        ("სალათები", "ქართული სალათი", "პომიდორი, კიტრი, ნიგვზით", 1200),
        ("სასმელები", "ლიმონათი", "0.5 ლ", 350)]),
    ("ტონე და კერა", "bakery", "საცხობი", "საბურთალო", "🥖", 10, 500, 4.7, [
        ("პური", "შოთის პური", "თონეში გამომცხვარი", 120),
        ("ხაჭაპური", "იმერული ხაჭაპური", "", 900),
        ("ხაჭაპური", "აჭარული ხაჭაპური", "კვერცხით და კარაქით", 1400),
        ("ცომეული", "ლობიანი", "", 700),
        ("ცომეული", "ფენოვანი ხაჭოთი", "", 450)]),
    ("პიცა ბოსტნიდან", "restaurant", "იტალიური", "ვერა", "🍕", 25, 2000, 4.5, [
        ("პიცა", "მარგარიტა", "32 სმ", 1900),
        ("პიცა", "პეპერონი", "32 სმ", 2300),
        ("პიცა", "ოთხი ყველი", "32 სმ", 2500),
        ("პასტა", "კარბონარა", "", 2100),
        ("სასმელები", "გაზიანი წყალი", "0.5 ლ", 250)]),
    ("მწვანე თასი", "restaurant", "ჯანსაღი", "ვაკე", "🥗", 15, 1500, 4.6, [
        ("თასები", "ქინოას თასი", "ავოკადო, ბოსტნეული", 2200),
        ("თასები", "ქათმის თასი", "შემწვარი ქათამი, ბრინჯი", 2400),
        ("სმუზი", "მწვანე სმუზი", "ისპანახი, ვაშლი, ბანანი", 1100)]),
    ("ღამის ბურგერი", "restaurant", "ამერიკული", "დიდუბე", "🍔", 20, 1800, 4.3, [
        ("ბურგერები", "კლასიკური ბურგერი", "საქონლის ხორცი, ჩედარი", 1900),
        ("ბურგერები", "ორმაგი ბურგერი", "", 2600),
        ("გარნირი", "კარტოფილი ფრი", "", 600),
        ("სასმელები", "მილქშეიკი", "ვანილი", 900)]),
    ("კუთხის მარკეტი", "grocery", "პროდუქტები", "საბურთალო", "🛒", 10, 1000, 4.4, [
        ("რძის პროდუქტები", "რძე 1 ლ", "", 450),
        ("რძის პროდუქტები", "იმერული ყველი 1 კგ", "", 1800),
        ("ხილი და ბოსტნეული", "ვაშლი 1 კგ", "", 350),
        ("ხილი და ბოსტნეული", "პომიდორი 1 კგ", "", 550),
        ("სხვა", "კვერცხი 10 ც", "", 650),
        ("სხვა", "წყალი 1.5 ლ", "", 150)]),
    ("ჯანმრთელობის აფთიაქი", "pharmacy", "აფთიაქი", "ჩუღურეთი", "💊", 5, 500, 4.6, [
        ("ჰიგიენა", "კბილის პასტა", "", 550),
        ("ჰიგიენა", "ხელის ანტისეპტიკი", "100 მლ", 400),
        ("ვიტამინები", "ვიტამინი C", "20 ტაბლეტი", 1200),
        ("პირველადი დახმარება", "ლეიკოპლასტირი", "20 ცალი", 300)]),
    ("დილის ფინჯანი", "cafe", "ყავა და დესერტი", "ვერა", "☕", 8, 500, 4.8, [
        ("ყავა", "ესპრესო", "ერთმაგი", 450),
        ("ყავა", "ამერიკანო", "300 მლ", 550),
        ("ყავა", "კაპუჩინო", "300 მლ, რძით", 700),
        ("ყავა", "ლატე", "400 მლ, რძით", 750),
        ("ყავა", "ფლეთ უაითი", "250 მლ", 750),
        ("ყავა", "ცივი ლატე", "400 მლ, ყინულით", 800),
        ("სხვა სასმელი", "ცხელი შოკოლადი", "300 მლ", 700),
        ("სხვა სასმელი", "ჩაი", "შავი ან მწვანე", 400),
        ("დესერტი", "კრუასანი", "კარაქიანი", 500),
        ("დესერტი", "ჩიზქეიქი", "1 ნაჭერი", 900)]),
    ("ყვავილების ეზო", "flowers", "ყვავილები", "მთაწმინდა", "💐", 15, 2000, 4.9, [
        ("თაიგულები", "ვარდების თაიგული", "11 ვარდი", 6500),
        ("თაიგულები", "ტიტების თაიგული", "15 ტიტა", 5500),
        ("სხვა", "ბარათი მილოცვით", "", 300)]),
]

DRIVERS = [
    ("გიორგი", "Toyota Prius", "TB-114-GE", "economy", 4.8),
    ("ნიკა", "Hyundai Elantra", "AA-532-BB", "economy", 4.7),
    ("ლევანი", "Honda Fit", "GG-207-RA", "economy", 4.6),
    ("თამარი", "Toyota Camry", "KO-888-MT", "comfort", 4.9),
    ("დავითი", "Mercedes E-Class", "EE-100-DV", "comfort", 4.9),
    ("ზურა", "Toyota Sienna", "XL-777-ZR", "xl", 4.7),
]


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._memory = sqlite3.connect(":memory:", check_same_thread=False) if self.path == ":memory:" else None
        with self.connect() as c:
            c.executescript(SCHEMA)
            self._migrate(c)
            self._seed(c)

    @contextmanager
    def connect(self):
        conn = self._memory or sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if self._memory is None:
                conn.close()

    @staticmethod
    def _migrate(c: sqlite3.Connection) -> None:
        """ძველ ბაზას (მისამართის ველების გარეშე) აკლებს სვეტებს ამატებს."""
        for table, added in (("food_orders", ADDED_COLUMNS), ("rides", RIDE_ADDED_COLUMNS)):
            have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            for col, ddl in added.items():
                if col not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

    @staticmethod
    def _seed(c: sqlite3.Connection) -> None:
        # ახალი ადგილი არსებულ ბაზასაც ემატება (სახელით ვამოწმებთ); მძღოლები მხოლოდ ცარიელ ბაზაში
        have = {r["name"] for r in c.execute("SELECT name FROM venues")}
        fresh = not have
        for name, kind, cuisine, district, emoji, prep, min_order, rating, menu in VENUES:
            if name in have:
                continue
            vid = c.execute("INSERT INTO venues (name, kind, cuisine, district, emoji, prep_minutes, min_order_minor, "
                            "rating) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (name, kind, cuisine, district, emoji, prep, min_order, rating)).lastrowid
            c.executemany("INSERT INTO menu_items (venue_id, section, name, description, price_minor) "
                          "VALUES (?, ?, ?, ?, ?)", [(vid, *m) for m in menu])
        if fresh:
            c.executemany("INSERT INTO drivers (name, car, plate, ride_class, rating) VALUES (?, ?, ?, ?, ?)", DRIVERS)
