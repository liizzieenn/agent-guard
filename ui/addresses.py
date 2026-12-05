"""მიწოდების მისამართები: თითოეული მომხმარებლის შენახული მისამართები (ცხრილი: ui/db.py, addresses).

- დადასტურებული მიზნის მისამართი ავტომატურად ინახება (remember), იგივე მისამართი ორჯერ არ იწერება.
- მეორე ყიდვისას აგენტი ამ სიას სთავაზობს (agent/loop.py: offer_saved_address → ბარათი ჩატში), მისამართს
  კი მიზანში ბაზიდან წერს და არა LLM-ის ტექსტიდან.
- „ანგარიშის" გვერდზე მისამართის შეცვლა და წაშლა შეიძლება.
"""
import re
import secrets
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from ui import db

FIELDS = ("recipient_ka", "phone", "city", "address_ka", "note_ka")


class AddressError(ValueError):
    """მომხმარებლისთვის გასაგები ქართული შეტყობინებით."""


@dataclass(frozen=True)
class Address:
    id: str
    recipient_ka: str
    phone: str
    city: str
    address_ka: str
    note_ka: str
    last_used_at: str

    def ship_to(self) -> dict:
        """მანდატის ship_to-ს ფორმატით (შენიშვნა მხოლოდ თუ არის)."""
        out = {k: getattr(self, k) for k in ("recipient_ka", "phone", "city", "address_ka")}
        return out | ({"note_ka": self.note_ka} if self.note_ka else {})

    def for_agent(self) -> dict:
        return {"address_id": self.id, **self.ship_to()}


def clean(fields: dict) -> dict:
    """ველები სივრცეების გარეშე და შემოწმებული (იგივე წესები, რაც აგენტის propose_intent-ში)."""
    out = {k: re.sub(r"\s+", " ", str(fields.get(k) or "")).strip() for k in FIELDS}
    names = {"recipient_ka": "მიმღები", "phone": "ტელეფონი", "city": "ქალაქი", "address_ka": "მისამართი"}
    missing = [names[k] for k in names if not out[k]]
    if missing:
        raise AddressError("შეავსეთ: " + ", ".join(missing) + ".")
    if sum(ch.isdigit() for ch in out["phone"]) < 9:
        raise AddressError("ტელეფონის ნომერი არასრულია (მინიმუმ 9 ციფრი).")
    return out


def _key(f: dict) -> tuple:
    """ერთი და იგივე მისამართი: ასოების ზომის, სივრცეების და ტელეფონის ფორმატის მიუხედავად."""
    return (f["recipient_ka"].lower(), re.sub(r"\D", "", f["phone"]), f["city"].lower(), f["address_ka"].lower())


def _row(r) -> Address:
    return Address(**{k: r[k] for k in ("id", *FIELDS, "last_used_at")})


def for_user(user_id: str) -> list[Address]:
    """ბოლოს გამოყენებული ზემოთ."""
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM addresses WHERE user_id = ? ORDER BY last_used_at DESC, rowid DESC",
                            (user_id,)).fetchall()
    return [_row(r) for r in rows]


def get(user_id: str, address_id: str) -> Address | None:
    return next((a for a in for_user(user_id) if a.id == address_id), None)


def remember(user_id: str, ship_to: dict) -> Address:
    """დადასტურებული მისამართი: ახალი ჩანაწერი, ან არსებულის „ბოლოს გამოყენებული" თარიღი."""
    f = clean(ship_to)
    now = datetime.now(UTC).isoformat(timespec="microseconds")  # ზუსტი რიგი, თუ ერთ წამში ორი დადასტურდა
    same = next((a for a in for_user(user_id) if _key(asdict(a)) == _key(f)), None)
    with db.connect() as conn:
        if same is not None:
            conn.execute("UPDATE addresses SET last_used_at = ?, note_ka = ? WHERE id = ? AND user_id = ?",
                         (now, f["note_ka"] or same.note_ka, same.id, user_id))
            address_id = same.id
        else:
            address_id = "adr_" + secrets.token_hex(6)
            conn.execute("INSERT INTO addresses (id, user_id, recipient_ka, phone, city, address_ka, note_ka, "
                         "created_at, last_used_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (address_id, user_id, *(f[k] for k in FIELDS), now, now))
    found = get(user_id, address_id)
    assert found is not None
    return found


def update(user_id: str, address_id: str, fields: dict) -> None:
    f = clean(fields)
    with db.connect() as conn:
        n = conn.execute("UPDATE addresses SET recipient_ka = ?, phone = ?, city = ?, address_ka = ?, note_ka = ? "
                         "WHERE id = ? AND user_id = ?", (*(f[k] for k in FIELDS), address_id, user_id)).rowcount
    if not n:
        raise AddressError("ასეთი მისამართი ვერ მოიძებნა.")


def delete(user_id: str, address_id: str) -> bool:
    with db.connect() as conn:
        return conn.execute("DELETE FROM addresses WHERE id = ? AND user_id = ?", (address_id, user_id)).rowcount > 0
