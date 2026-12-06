"""ტაქსის გამოძახება: ფასის შეფასება, გამოძახება, მძღოლის მინიჭება, გაუქმება."""
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from server import geo
from server.api_food import Card
from server.db import Database, now
from server.deps import Settings, current_user, db, settings
from server.payments import PaymentError, charge_card
from server.status import LABELS, RIDE_CANCELLABLE, RIDE_FLOW, advance

router = APIRouter(prefix="/api/taxi")

# კლასი → (სახელი, ჩასხდომა, 1 km, 1 წთ, მინიმუმი, ადგილები) თეთრებში
CLASSES = {
    "economy": ("ეკონომი", 150, 70, 15, 400, 4),
    "comfort": ("კომფორტი", 250, 100, 20, 700, 4),
    "xl": ("XL", 300, 120, 25, 900, 6),
}
CANCEL_FEE_MINOR = 200  # მძღოლი უკვე მოდის


class RideQuoteIn(BaseModel):
    from_district: str
    to_district: str


class RideIn(RideQuoteIn):
    from_street: str = Field(min_length=3, max_length=120)
    to_street: str = Field(min_length=3, max_length=120)
    ride_class: Literal["economy", "comfort", "xl"]
    payment_method: Literal["card", "cash"]
    card: Card | None = None
    from_lat: float | None = Field(default=None, ge=-90, le=90)   # რუკიდან/GPS-დან (არასავალდებულო)
    from_lng: float | None = Field(default=None, ge=-180, le=180)
    to_lat: float | None = Field(default=None, ge=-90, le=90)
    to_lng: float | None = Field(default=None, ge=-180, le=180)
    note: str = Field(default="", max_length=200)                 # მაგ. „მე-2 სადარბაზოსთან“


def fare(ride_class: str, km: float, minutes: int) -> int:
    _, base, per_km, per_min, minimum, _ = CLASSES[ride_class]
    return max(minimum, base + round(km * per_km) + minutes * per_min)


def _trip(a: str, b: str) -> tuple[float, int]:
    try:
        km = geo.distance_km(a, b)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return km, geo.minutes_for(km)


@router.post("/quote")
def quote(body: RideQuoteIn):
    km, minutes = _trip(body.from_district, body.to_district)
    return {"distance_km": km, "minutes": minutes,
            "options": [{"ride_class": k, "name": v[0], "seats": v[5], "fare_minor": fare(k, km, minutes),
                         "pickup_minutes": 3 + i * 2} for i, (k, v) in enumerate(CLASSES.items())]}


def _assign_driver(c, ride_id: int, status: str) -> None:
    if status != "driver_assigned":
        return
    cls = c.execute("SELECT ride_class FROM rides WHERE id = ?", (ride_id,)).fetchone()["ride_class"]
    d = c.execute("SELECT id FROM drivers WHERE ride_class = ? ORDER BY RANDOM() LIMIT 1", (cls,)).fetchone()
    c.execute("UPDATE rides SET driver_id = ? WHERE id = ?", (d["id"] if d else None, ride_id))


def ride_out(c, row) -> dict:
    d = c.execute("SELECT name, car, plate, rating FROM drivers WHERE id = ?", (row["driver_id"],)).fetchone() \
        if row["driver_id"] else None
    return {"id": row["id"], "number": row["number"], "type": "taxi", "ride_class": row["ride_class"],
            "ride_class_ka": CLASSES[row["ride_class"]][0],
            "from": {"district": row["from_district"], "street": row["from_street"]},
            "to": {"district": row["to_district"], "street": row["to_street"]},
            "distance_km": row["distance_km"], "minutes": row["minutes"], "total_minor": row["fare_minor"],
            "payment_method": row["payment_method"], "payment_status": row["payment_status"],
            "card_last4": row["card_last4"], "driver": dict(d) if d else None,
            "status": row["status"], "status_ka": LABELS[row["status"]], "flow": RIDE_FLOW,
            "note": row["note"], "created_at": row["created_at"], "can_cancel": row["status"] in RIDE_CANCELLABLE}


@router.post("/rides", status_code=201)
def request_ride(body: RideIn, user: dict = Depends(current_user), database: Database = Depends(db)):
    if body.from_district == body.to_district and body.from_street.strip() == body.to_street.strip():
        raise HTTPException(422, "საიდან და სად ერთი და იგივე მისამართია.")
    km, minutes = _trip(body.from_district, body.to_district)
    price = fare(body.ride_class, km, minutes)
    last4, pay_status = None, "cash_to_driver"
    if body.payment_method == "card":
        try:
            last4 = charge_card(body.card.model_dump() if body.card else None)
        except PaymentError as e:
            raise HTTPException(402, {"code": e.code, "message": e.message}) from None
        pay_status = "paid"
    ts = now()
    with database.connect() as c:
        rid = c.execute(
            "INSERT INTO rides (number, user_id, ride_class, from_district, from_street, to_district, to_street, "
            "distance_km, minutes, fare_minor, payment_method, payment_status, card_last4, status, status_at, "
            "created_at, from_lat, from_lng, to_lat, to_lng, note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'searching', ?, ?, ?, ?, ?, ?, ?)",
            ("T-" + secrets.token_hex(3).upper(), user["id"], body.ride_class, body.from_district,
             body.from_street.strip(), body.to_district, body.to_street.strip(), km, minutes, price,
             body.payment_method, pay_status, last4, ts, ts, body.from_lat, body.from_lng, body.to_lat, body.to_lng,
             body.note.strip())).lastrowid
        return {"ride": ride_out(c, c.execute("SELECT * FROM rides WHERE id = ?", (rid,)).fetchone())}


def load_ride(c, ride_id: int, cfg: Settings, user_id: int | None = None):
    row = c.execute("SELECT * FROM rides WHERE id = ?", (ride_id,)).fetchone()
    if not row or (user_id is not None and row["user_id"] != user_id):
        raise HTTPException(404, "მგზავრობა ვერ მოიძებნა.")
    return advance(c, "rides", row, RIDE_FLOW, cfg.step_seconds, on_enter=_assign_driver)


@router.get("/rides/{ride_id}")
def get_ride(ride_id: int, user: dict = Depends(current_user), database: Database = Depends(db),
             cfg: Settings = Depends(settings)):
    with database.connect() as c:
        return {"ride": ride_out(c, load_ride(c, ride_id, cfg, user["id"]))}


@router.post("/rides/{ride_id}/cancel")
def cancel_ride(ride_id: int, user: dict = Depends(current_user), database: Database = Depends(db),
                cfg: Settings = Depends(settings)):
    with database.connect() as c:
        row = load_ride(c, ride_id, cfg, user["id"])
        if row["status"] not in RIDE_CANCELLABLE:
            raise HTTPException(409, "მგზავრობა უკვე დაიწყო და აღარ უქმდება.")
        fee = CANCEL_FEE_MINOR if row["status"] == "arriving" else 0
        if row["payment_status"] == "paid":
            pay = "partially_refunded" if fee else "refunded"
        else:
            pay = "cancel_fee_due" if fee else "not_required"
        c.execute("UPDATE rides SET status = 'cancelled', status_at = ?, payment_status = ?, fare_minor = ? "
                  "WHERE id = ?", (now(), pay, fee, ride_id))
        out = ride_out(c, c.execute("SELECT * FROM rides WHERE id = ?", (ride_id,)).fetchone())
        return {"ride": out, "cancel_fee_minor": fee}
