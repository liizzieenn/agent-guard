"""მყიდველის API: პროდუქტები, კალათის ფასი, შეკვეთები, გაუქმება და თანხის დაბრუნების მოთხოვნა."""
from __future__ import annotations

import json
import sqlite3
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .db import now_iso
from .invoice import render_order_invoice
from .solana_pay import explorer_tx, lamports_for, memo_for
from .deps import current_user, get_db, require_user
from .membership import delivery_fee, get_store_settings, is_member
from .orders import (OrderError, confirm_solana_payment, cancel_order, create_order, get_order, refresh_pending_payment,
                     refund_amount_for_items, serialize_order, start_card_payment)
from .pricing import PricingError, active_promotions, display_promotion, price_cart, promotion_label
from .security import normalize_phone

router = APIRouter(prefix="/api", tags=["shop"])


# ---------- პროდუქტები ----------

def return_policy_ka(return_days: int) -> str:
    """მაღაზიის დაბრუნების წესი (store_settings.return_days), ყველა ნივთზე ერთნაირი."""
    if return_days <= 0:
        return "ამ ნივთის დაბრუნება ან გაცვლა არ ხდება."
    return f"დაბრუნება შესაძლებელია მიღებიდან {return_days} დღის განმავლობაში; თანხა უბრუნდება იმავე გადახდის მეთოდს."


def serialize_product(db: sqlite3.Connection, product: sqlite3.Row, promotions, member_promotions=()) -> dict:
    images = [row["path"] for row in db.execute(
        "SELECT path FROM product_images WHERE product_id = ? ORDER BY position, id", (product["id"],))]
    return {
        "id": product["id"], "name": product["name"], "category": product["category"],
        "price_minor": product["price_minor"], "description": product["description"],
        "is_active": bool(product["is_active"]), "images": images, "stock": product["stock"],
        "promotion": display_promotion(promotions, product),
        # არაგამომწერს ვაჩვენებთ, რას მიიღებდა გამოწერით
        "member_promotion": display_promotion(member_promotions, product) if member_promotions else None,
        "return_policy_ka": return_policy_ka(get_store_settings(db)["return_days"]),
    }


@router.get("/products")
def list_products(user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    member = is_member(db, user["id"] if user else None)
    promotions = active_promotions(db, member=member)
    teaser = () if member else active_promotions(db, members_only=True)
    products = db.execute("SELECT * FROM products WHERE is_active = 1 ORDER BY id").fetchall()
    store = get_store_settings(db)
    return {"products": [serialize_product(db, p, promotions, teaser) for p in products], "member": member,
            "delivery_days": store["delivery_days"],
            "payment_methods": ["cash", "card"] + (["solana"] if store["solana_enabled"] else [])}


@router.get("/promotions")
def list_active_promotions(user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    """საჯარო აქციები + გამომწერების აქციები (members_only ნიშნით, რომ არაგამომწერმაც დაინახოს)."""
    return {"promotions": [
        {"id": p["id"], "title": p["title"], "label": promotion_label(p), "category": p["category"],
         "product_id": p["product_id"], "ends_at": p["ends_at"], "members_only": bool(p["members_only"])}
        for p in active_promotions(db, member=True)]}


# ---------- კალათა ----------

class CartItem(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=99)


class QuoteBody(BaseModel):
    items: List[CartItem] = Field(max_length=50)


def _totals(lines, store: dict, member: bool) -> dict:
    subtotal = sum(l.unit_price_minor * l.quantity for l in lines)
    discount = sum(l.discount_minor for l in lines)
    fee = delivery_fee(store, subtotal - discount, member)
    return {"subtotal_minor": subtotal, "discount_minor": discount, "delivery_fee_minor": fee,
            "total_minor": subtotal - discount + fee}


def _quote(db: sqlite3.Connection, items: List[dict], member: bool) -> dict:
    store = get_store_settings(db)
    lines = price_cart(db, items, member=member)
    data = {
        "lines": [{"product_id": l.product_id, "name": l.name, "unit_price_minor": l.unit_price_minor,
                   "quantity": l.quantity, "discount_minor": l.discount_minor, "total_minor": l.total_minor,
                   "promotion_title": l.promotion_title} for l in lines],
        **_totals(lines, store, member),
        "member": member,
        "free_delivery_from_minor": store["free_delivery_from_minor"],
        "delivery_days": store["delivery_days"],
        "member_savings_minor": 0,
    }
    if not member and store["subscription_enabled"]:
        # რამდენს დაზოგავდა ამ კალათაზე გამოწერით (მიტანა + გამომწერების აქციები)
        member_total = _totals(price_cart(db, items, member=True), store, True)["total_minor"]
        data["member_savings_minor"] = max(data["total_minor"] - member_total, 0)
        data["subscription_price_minor"] = store["subscription_price_minor"]
    return data


@router.post("/cart/quote")
def quote_cart(body: QuoteBody, user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    try:
        return _quote(db, [item.model_dump() for item in body.items], is_member(db, user["id"] if user else None))
    except PricingError as exc:
        raise HTTPException(422, str(exc)) from exc


# ---------- შეკვეთა ----------

class Contact(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=6, max_length=20)


class Address(BaseModel):
    city: str = Field(min_length=2, max_length=60)
    street: str = Field(min_length=2, max_length=120)
    house_number: str = Field(min_length=1, max_length=20)
    details: str = Field(default="", max_length=300)
    door_code: str = Field(default="", max_length=20)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)


class OrderBody(BaseModel):
    items: List[CartItem] = Field(min_length=1, max_length=50)
    contact: Contact
    address: Address
    payment_method: Literal["cash", "card", "solana"]
    expected_solana_payer: Optional[str] = Field(default=None, min_length=32, max_length=44)


def _order_or_404(db: sqlite3.Connection, order_id: int, user: sqlite3.Row) -> sqlite3.Row:
    order = get_order(db, order_id)
    # სხვისი შეკვეთა 404-ს აბრუნებს, რომ არსებობაც არ გამჟღავნდეს
    if order is None or (order["user_id"] != user["id"] and user["role"] != "admin"):
        raise HTTPException(404, "შეკვეთა ვერ მოიძებნა.")
    return order


def _order_response(request: Request, db: sqlite3.Connection, order_id: int) -> dict:
    window = request.app.state.settings.refund_window_days
    order = get_order(db, order_id)
    data = serialize_order(db, order, window)
    if order["payment_method"] == "solana":
        data["solana"] = _solana_details(request, db, order)
    return data


def _solana_details(request: Request, db: sqlite3.Connection, order: sqlite3.Row) -> dict:
    """რას და სად გადაიხდის მყიდველი (devnet). გადახდის შემდეგ: ტრანზაქციის ბმული."""
    rate = get_store_settings(db)["solana_lamports_per_gel"]
    paid = db.execute("SELECT pay_id FROM payments WHERE order_id = ? AND provider = 'solana' ORDER BY id DESC LIMIT 1",
                      (order["id"],)).fetchone()
    return {"network": "devnet", "wallet": request.app.state.solana.address,
            "lamports": lamports_for(order["total_minor"], rate), "memo": memo_for(order["number"]),
            "signature": paid["pay_id"] if paid else None,
            "explorer_url": explorer_tx(paid["pay_id"]) if paid else None}


@router.post("/orders", status_code=201)
def place_order(body: OrderBody, request: Request, user=Depends(require_user), db: sqlite3.Connection = Depends(get_db)):
    phone = normalize_phone(body.contact.phone)
    if phone is None:
        raise HTTPException(422, "ტელეფონის ნომერი არასწორია. საქართველოს მობილური: 9 ციფრი, იწყება 5-ით.")
    if body.expected_solana_payer is not None:
        from solders.pubkey import Pubkey
        try:
            if body.payment_method != "solana":
                raise ValueError("wallet is only for Solana")
            Pubkey.from_string(body.expected_solana_payer)
        except ValueError as exc:
            raise HTTPException(422, "Solana საფულის საჯარო მისამართი არასწორია.") from exc
    member = is_member(db, user["id"])
    if body.payment_method == "solana" and not get_store_settings(db)["solana_enabled"]:
        raise HTTPException(409, "Solana-თი გადახდა ამ მაღაზიაში ჩართული არ არის.")
    try:
        lines = price_cart(db, [item.model_dump() for item in body.items], member=member)
    except PricingError as exc:
        raise HTTPException(422, str(exc)) from exc
    fee = _totals(lines, get_store_settings(db), member)["delivery_fee_minor"]

    address = body.address.model_dump()
    for key in ("city", "street", "house_number", "details", "door_code"):
        address[key] = address[key].strip()
    try:
        order_id = create_order(db, user_id=user["id"], lines=lines, payment_method=body.payment_method,
                                contact={"name": body.contact.name.strip(), "phone": phone}, address=address,
                                delivery_fee_minor=fee, member=member, expected_solana_payer=body.expected_solana_payer)
    except OrderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc

    payment_url = None
    if body.payment_method == "card":
        state = request.app.state
        try:
            payment_url = start_card_payment(db, state.payment_provider, get_order(db, order_id),
                                             state.settings.public_url)
        except OrderError as exc:
            # შეკვეთა რჩება "გადახდის მოლოდინში"; მომხმარებელს შეუძლია თავიდან სცადოს "ჩემი შეკვეთებიდან"
            return {"order": _order_response(request, db, order_id), "payment_url": None, "payment_error": str(exc)}
    return {"order": _order_response(request, db, order_id), "payment_url": payment_url}


@router.get("/orders")
def my_orders(request: Request, user=Depends(require_user), db: sqlite3.Connection = Depends(get_db)):
    window = request.app.state.settings.refund_window_days
    orders = db.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()
    return {"orders": [serialize_order(db, order, window) for order in orders]}


@router.get("/orders/{order_id}")
def order_detail(order_id: int, request: Request, user=Depends(require_user), db: sqlite3.Connection = Depends(get_db)):
    order = _order_or_404(db, order_id, user)
    refresh_pending_payment(db, request.app.state.payment_provider, order)
    return {"order": _order_response(request, db, order_id)}


@router.get("/orders/{order_id}/invoice", response_class=HTMLResponse)
def order_invoice(order_id: int, request: Request, user=Depends(require_user), db: sqlite3.Connection = Depends(get_db)):
    """დასაბეჭდი ინვოისი: მყიდველს საკუთარ შეკვეთაზე, ადმინს ნებისმიერზე."""
    order = _order_or_404(db, order_id, user)
    data = serialize_order(db, order, request.app.state.settings.refund_window_days, include_customer=True)
    return HTMLResponse(render_order_invoice(data, get_store_settings(db), data.get("account")))


@router.post("/orders/{order_id}/pay")
def retry_payment(order_id: int, request: Request, user=Depends(require_user), db: sqlite3.Connection = Depends(get_db)):
    order = _order_or_404(db, order_id, user)
    state = request.app.state
    order = refresh_pending_payment(db, state.payment_provider, order)
    try:
        url = start_card_payment(db, state.payment_provider, order, state.settings.public_url)
    except OrderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {"payment_url": url}


@router.post("/orders/{order_id}/cancel")
def cancel_my_order(order_id: int, request: Request, user=Depends(require_user), db: sqlite3.Connection = Depends(get_db)):
    order = _order_or_404(db, order_id, user)
    if order["user_id"] != user["id"]:
        raise HTTPException(404, "შეკვეთა ვერ მოიძებნა.")
    try:
        cancel_order(db, request.app.state.payment_provider, order, by_admin=False, solana=request.app.state.solana)
    except OrderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {"order": _order_response(request, db, order_id)}


@router.get("/solana")
def solana_info(request: Request, db: sqlite3.Connection = Depends(get_db)):
    """Solana devnet: ჩართულია თუ არა, მაღაზიის საფულე და დემოს კურსი (lamports ერთ ლარზე)."""
    store = get_store_settings(db)
    if not store["solana_enabled"]:
        return {"enabled": False}
    return {"enabled": True, "network": "devnet", "wallet": request.app.state.solana.address,
            "lamports_per_gel": store["solana_lamports_per_gel"]}


class SolanaPayBody(BaseModel):
    signature: str = Field(min_length=40, max_length=100)


@router.post("/orders/{order_id}/solana")
def pay_with_solana(order_id: int, body: SolanaPayBody, request: Request, user=Depends(require_user),
                    db: sqlite3.Connection = Depends(get_db)):
    """მყიდველმა devnet-ზე გადაიხადა: მაღაზია ტრანზაქციას ქსელში ამოწმებს და შეკვეთას გადახდილად ნიშნავს."""
    order = _order_or_404(db, order_id, user)
    if order["user_id"] != user["id"]:
        raise HTTPException(404, "შეკვეთა ვერ მოიძებნა.")
    try:
        confirm_solana_payment(db, request.app.state.solana, order, body.signature,
                               get_store_settings(db)["solana_lamports_per_gel"])
    except OrderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {"order": _order_response(request, db, order_id)}


class RefundItem(BaseModel):
    item_id: int
    quantity: int = Field(ge=1, le=99)


class RefundBody(BaseModel):
    reason: str = Field(min_length=5, max_length=500)
    items: List[RefundItem] = Field(min_length=1, max_length=50)


@router.post("/orders/{order_id}/refund-requests", status_code=201)
def request_refund(order_id: int, body: RefundBody, request: Request, user=Depends(require_user),
                   db: sqlite3.Connection = Depends(get_db)):
    order = _order_or_404(db, order_id, user)
    if order["user_id"] != user["id"]:
        raise HTTPException(404, "შეკვეთა ვერ მოიძებნა.")
    current = _order_response(request, db, order_id)
    if not current["can_request_refund"]:
        raise HTTPException(409, "ამ შეკვეთაზე თანხის დაბრუნების მოთხოვნა ახლა შეუძლებელია.")
    requested = {}
    for item in body.items:
        requested[item.item_id] = requested.get(item.item_id, 0) + item.quantity
    try:
        lines = refund_amount_for_items(db, order, requested)
    except OrderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    amount = sum(line["amount_minor"] for line in lines)
    db.execute(
        "INSERT INTO refund_requests (order_id, user_id, reason, amount_minor, items_json, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, 'requested', ?)",
        (order_id, user["id"], body.reason.strip(), amount, json.dumps(lines, ensure_ascii=False), now_iso()))
    return {"order": _order_response(request, db, order_id)}
