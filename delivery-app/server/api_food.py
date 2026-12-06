"""საჭმლისა და პროდუქტების მიტანა: ადგილები, მენიუ, ფასის გამოთვლა, შეკვეთა, გაუქმება."""
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from server import geo
from server.db import Database, now
from server.deps import Settings, current_user, db, settings
from server.payments import PaymentError, charge_card
from server.status import FOOD_CANCELLABLE, FOOD_FLOW, LABELS, advance

router = APIRouter(prefix="/api")

KINDS = {"restaurant": "რესტორნები", "cafe": "კაფეები", "bakery": "საცხობები", "grocery": "მარკეტები",
         "pharmacy": "აფთიაქები", "flowers": "ყვავილები"}
DELIVERY_PERCENT = 15  # მიტანის საფასური: შეკვეთის ღირებულების 15%, ყველა ადგილზე ერთნაირად


def delivery_fee(subtotal_minor: int) -> int:
    return round(subtotal_minor * DELIVERY_PERCENT / 100)


class Card(BaseModel):
    number: str = Field(max_length=30)
    expiry: str = Field(max_length=7)
    cvc: str = Field(max_length=4)
    holder: str = Field(default="", max_length=80)


class Line(BaseModel):
    item_id: int
    quantity: int = Field(ge=1, le=50)


class QuoteIn(BaseModel):
    venue_id: int
    items: list[Line] = Field(min_length=1, max_length=40)
    district: str


class Contact(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    phone: str = Field(min_length=9, max_length=20)


class Address(BaseModel):
    """როგორც „ყველაფერში“ (my-store/server/api_shop.py Address)."""
    city: str = Field(min_length=2, max_length=60)
    street: str = Field(min_length=2, max_length=120)
    house_number: str = Field(min_length=1, max_length=20)
    details: str = Field(default="", max_length=300)    # სადარბაზო, სართული, ბინა, ორიენტირი
    door_code: str = Field(default="", max_length=20)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


class OrderIn(QuoteIn):
    contact: Contact
    address: Address
    note: str = Field(default="", max_length=300)        # კომენტარი კურიერს
    payment_method: Literal["card", "cash"]
    card: Card | None = None


def _venue(row, district: str | None = None) -> dict:
    out = {"id": row["id"], "name": row["name"], "kind": row["kind"], "kind_ka": KINDS.get(row["kind"], ""),
           "cuisine": row["cuisine"], "district": row["district"], "emoji": row["emoji"],
           "rating": row["rating"], "min_order_minor": row["min_order_minor"], "is_open": bool(row["is_open"]),
           "prep_minutes": row["prep_minutes"], "delivery_percent": DELIVERY_PERCENT}
    if district:
        km = geo.distance_km(row["district"], district)
        out |= {"distance_km": km,
                "eta_minutes": row["prep_minutes"] + geo.minutes_for(km) + 5}
    return out


@router.get("/districts")
def districts():
    return {"districts": list(geo.DISTRICTS), "centers": geo.DISTRICTS}


@router.get("/venues")
def venues(kind: str | None = None, district: str | None = None, q: str | None = None,
           database: Database = Depends(db)):
    if district:
        try:
            geo.check(district)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    with database.connect() as c:
        rows = c.execute("SELECT * FROM venues ORDER BY rating DESC, id").fetchall()
        items = c.execute("SELECT venue_id, name FROM menu_items").fetchall()
    out = [_venue(r, district) for r in rows if not kind or r["kind"] == kind]
    if q:
        ql = q.strip().lower()
        names = {}
        for i in items:
            names.setdefault(i["venue_id"], []).append(i["name"].lower())
        out = [v for v in out if ql in v["name"].lower() or ql in v["cuisine"].lower()
               or any(ql in n for n in names.get(v["id"], []))]
    return {"venues": out, "kinds": KINDS}


@router.get("/venues/{venue_id}")
def venue(venue_id: int, district: str | None = None, database: Database = Depends(db)):
    with database.connect() as c:
        row = c.execute("SELECT * FROM venues WHERE id = ?", (venue_id,)).fetchone()
        if not row:
            raise HTTPException(404, "ადგილი ვერ მოიძებნა.")
        menu = c.execute("SELECT id, section, name, description, price_minor, is_available FROM menu_items "
                         "WHERE venue_id = ? ORDER BY id", (venue_id,)).fetchall()
    return {"venue": _venue(row, district if district in geo.DISTRICTS else None),
            "menu": [dict(m) | {"is_available": bool(m["is_available"])} for m in menu]}


def _quote(c, body: QuoteIn) -> dict:
    try:
        geo.check(body.district)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    v = c.execute("SELECT * FROM venues WHERE id = ?", (body.venue_id,)).fetchone()
    if not v:
        raise HTTPException(404, "ადგილი ვერ მოიძებნა.")
    if not v["is_open"]:
        raise HTTPException(409, "ადგილი ახლა დაკეტილია.")
    lines, subtotal = [], 0
    for line in body.items:
        it = c.execute("SELECT * FROM menu_items WHERE id = ? AND venue_id = ?", (line.item_id, v["id"])).fetchone()
        if not it:
            raise HTTPException(422, f"პროდუქტი {line.item_id} ამ ადგილის მენიუში არ არის.")
        if not it["is_available"]:
            raise HTTPException(409, f"„{it['name']}“ ახლა არ არის.")
        lines.append({"item_id": it["id"], "name": it["name"], "unit_price_minor": it["price_minor"],
                      "quantity": line.quantity, "line_total_minor": it["price_minor"] * line.quantity})
        subtotal += it["price_minor"] * line.quantity
    info = _venue(v, body.district)
    return {"venue": info, "lines": lines, "subtotal_minor": subtotal,
            "delivery_percent": DELIVERY_PERCENT, "delivery_fee_minor": delivery_fee(subtotal),
            "total_minor": subtotal + delivery_fee(subtotal),
            "eta_minutes": info["eta_minutes"], "min_order_ok": subtotal >= v["min_order_minor"]}


@router.post("/food/quote")
def quote(body: QuoteIn, database: Database = Depends(db)):
    with database.connect() as c:
        return _quote(c, body)


def food_order_out(c, row) -> dict:
    items = c.execute("SELECT name, unit_price_minor, quantity FROM food_order_items WHERE order_id = ?",
                      (row["id"],)).fetchall()
    v = c.execute("SELECT name, emoji FROM venues WHERE id = ?", (row["venue_id"],)).fetchone()
    return {"id": row["id"], "number": row["number"], "type": "food", "venue": dict(v),
            "items": [dict(i) for i in items], "district": row["district"], "street": row["street"],
            "contact": {"name": row["customer_name"], "phone": row["phone"]},
            "address": {"city": row["city"], "street": row["street"], "house_number": row["house_number"],
                        "details": row["address_details"], "door_code": row["door_code"],
                        "lat": row["lat"], "lng": row["lng"]},
            "note": row["note"], "delivery_percent": DELIVERY_PERCENT,
            "subtotal_minor": row["subtotal_minor"], "delivery_fee_minor": row["delivery_fee_minor"],
            "total_minor": row["total_minor"], "payment_method": row["payment_method"],
            "payment_status": row["payment_status"], "card_last4": row["card_last4"],
            "status": row["status"], "status_ka": LABELS[row["status"]], "flow": FOOD_FLOW,
            "eta_minutes": row["eta_minutes"], "created_at": row["created_at"],
            "can_cancel": row["status"] in FOOD_CANCELLABLE}


@router.post("/food/orders", status_code=201)
def place_order(body: OrderIn, user: dict = Depends(current_user), database: Database = Depends(db)):
    with database.connect() as c:
        q = _quote(c, body)
        if not q["min_order_ok"]:
            raise HTTPException(409, f"მინიმალური შეკვეთა: {q['venue']['min_order_minor'] / 100:.2f} ₾.")
    last4, pay_status = None, "cash_on_delivery"
    if body.payment_method == "card":
        try:
            last4 = charge_card(body.card.model_dump() if body.card else None)
        except PaymentError as e:
            raise HTTPException(402, {"code": e.code, "message": e.message}) from None
        pay_status = "paid"
    ts, ad = now(), body.address
    with database.connect() as c:
        oid = c.execute(
            "INSERT INTO food_orders (number, user_id, venue_id, district, street, phone, note, subtotal_minor, "
            "delivery_fee_minor, total_minor, payment_method, payment_status, card_last4, status, status_at, "
            "customer_name, city, house_number, address_details, door_code, lat, lng, "
            "eta_minutes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'accepted', ?, "
            "?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("F-" + secrets.token_hex(3).upper(), user["id"], body.venue_id, body.district, ad.street.strip(),
             body.contact.phone.strip(), body.note.strip(), q["subtotal_minor"], q["delivery_fee_minor"],
             q["total_minor"], body.payment_method, pay_status, last4, ts,
             body.contact.name.strip(), ad.city.strip(), ad.house_number.strip(), ad.details.strip(),
             ad.door_code.strip(), ad.lat, ad.lng, q["eta_minutes"], ts)).lastrowid
        c.executemany("INSERT INTO food_order_items (order_id, item_id, name, unit_price_minor, quantity) "
                      "VALUES (?, ?, ?, ?, ?)",
                      [(oid, ln["item_id"], ln["name"], ln["unit_price_minor"], ln["quantity"]) for ln in q["lines"]])
        return {"order": food_order_out(c, c.execute("SELECT * FROM food_orders WHERE id = ?", (oid,)).fetchone())}


def load_food(c, order_id: int, cfg: Settings, user_id: int | None = None):
    row = c.execute("SELECT * FROM food_orders WHERE id = ?", (order_id,)).fetchone()
    if not row or (user_id is not None and row["user_id"] != user_id):
        raise HTTPException(404, "შეკვეთა ვერ მოიძებნა.")
    return advance(c, "food_orders", row, FOOD_FLOW, cfg.step_seconds)


@router.get("/food/orders/{order_id}")
def get_order(order_id: int, user: dict = Depends(current_user), database: Database = Depends(db),
              cfg: Settings = Depends(settings)):
    with database.connect() as c:
        return {"order": food_order_out(c, load_food(c, order_id, cfg, user["id"]))}


@router.post("/food/orders/{order_id}/cancel")
def cancel_order(order_id: int, user: dict = Depends(current_user), database: Database = Depends(db),
                 cfg: Settings = Depends(settings)):
    with database.connect() as c:
        row = load_food(c, order_id, cfg, user["id"])
        if row["status"] not in FOOD_CANCELLABLE:
            raise HTTPException(409, "შეკვეთა უკვე მზადდება და აღარ უქმდება.")
        pay = "refunded" if row["payment_status"] == "paid" else "not_required"
        c.execute("UPDATE food_orders SET status = 'cancelled', status_at = ?, payment_status = ? WHERE id = ?",
                  (now(), pay, order_id))
        return {"order": food_order_out(c, c.execute("SELECT * FROM food_orders WHERE id = ?",
                                                     (order_id,)).fetchone())}
