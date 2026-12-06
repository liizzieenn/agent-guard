"""„ჩემი შეკვეთები“ (მომხმარებელი) და ადმინის პანელი (ყველა შეკვეთა, სტატუსის ხელით შეცვლა, ადგილის დაკეტვა)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from server.api_food import food_order_out, load_food
from server.api_taxi import _assign_driver, load_ride, ride_out
from server.db import Database, now
from server.deps import Settings, admin_user, current_user, db, settings
from server.status import FOOD_FLOW, RIDE_FLOW

router = APIRouter(prefix="/api")


def _all(c, cfg: Settings, user_id: int | None) -> list[dict]:
    where, args = ("WHERE user_id = ?", (user_id,)) if user_id is not None else ("", ())
    food = [food_order_out(c, load_food(c, r["id"], cfg))
            for r in c.execute(f"SELECT id FROM food_orders {where}", args).fetchall()]
    rides = [ride_out(c, load_ride(c, r["id"], cfg))
             for r in c.execute(f"SELECT id FROM rides {where}", args).fetchall()]
    return sorted(food + rides, key=lambda o: o["created_at"], reverse=True)


@router.get("/my/orders")
def my_orders(user: dict = Depends(current_user), database: Database = Depends(db),
              cfg: Settings = Depends(settings)):
    with database.connect() as c:
        return {"orders": _all(c, cfg, user["id"])}


@router.get("/admin/orders")
def admin_orders(_: dict = Depends(admin_user), database: Database = Depends(db), cfg: Settings = Depends(settings)):
    with database.connect() as c:
        return {"orders": _all(c, cfg, None)}


class StatusIn(BaseModel):
    status: str


@router.post("/admin/{kind}/{order_id}/status")
def set_status(kind: Literal["food", "taxi"], order_id: int, body: StatusIn, _: dict = Depends(admin_user),
               database: Database = Depends(db)):
    table, flow = ("food_orders", FOOD_FLOW) if kind == "food" else ("rides", RIDE_FLOW)
    if body.status not in flow + ["cancelled"]:
        raise HTTPException(422, "უცნობი სტატუსი.")
    with database.connect() as c:
        if not c.execute(f"SELECT 1 FROM {table} WHERE id = ?", (order_id,)).fetchone():
            raise HTTPException(404, "ვერ მოიძებნა.")
        c.execute(f"UPDATE {table} SET status = ?, status_at = ?, auto = 0 WHERE id = ?",
                  (body.status, now(), order_id))
        if kind == "taxi":
            _assign_driver(c, order_id, body.status)
        return {"ok": True}


class VenueIn(BaseModel):
    is_open: bool


@router.post("/admin/venues/{venue_id}")
def set_venue(venue_id: int, body: VenueIn, _: dict = Depends(admin_user), database: Database = Depends(db)):
    with database.connect() as c:
        if not c.execute("UPDATE venues SET is_open = ? WHERE id = ?", (int(body.is_open), venue_id)).rowcount:
            raise HTTPException(404, "ადგილი ვერ მოიძებნა.")
    return {"ok": True}
