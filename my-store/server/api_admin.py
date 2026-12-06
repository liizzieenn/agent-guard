"""ადმინის API: შეკვეთები, პროდუქტები (ფოტოებით), აქციები, თანხის დაბრუნების მოთხოვნები, მომხმარებლები,
მიტანის/გამოწერის პარამეტრები და გამომწერები."""
from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timezone
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .db import now_iso, transaction
from .deps import get_db, require_admin
from .orders import (OrderError, cancel_order, complete_refund_request, get_order, serialize_order,
                     serialize_refund)
from .pricing import active_promotions, promotion_label
from .api_shop import serialize_product
from .membership import (SELLER_FIELDS, SubscriptionError, get_store_settings, refund_subscription, run_renewals,
                         subscription_is_active, update_store_settings)

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGES_PER_PRODUCT = 8
IMAGE_SIGNATURES = {b"\xff\xd8\xff": "jpg", b"\x89PNG\r\n\x1a\n": "png"}


# ---------- შეკვეთები ----------

@router.get("/orders")
def admin_orders(request: Request, db: sqlite3.Connection = Depends(get_db)):
    window = request.app.state.settings.refund_window_days
    orders = db.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 500").fetchall()
    return {"orders": [serialize_order(db, o, window, include_customer=True) for o in orders]}


class OrderStatusBody(BaseModel):
    status: Literal["new", "confirmed", "delivering", "delivered", "cancelled"]


@router.patch("/orders/{order_id}")
def update_order(order_id: int, body: OrderStatusBody, request: Request, db: sqlite3.Connection = Depends(get_db)):
    order = get_order(db, order_id)
    if order is None:
        raise HTTPException(404, "შეკვეთა ვერ მოიძებნა.")
    if order["status"] == "cancelled":
        raise HTTPException(409, "გაუქმებული შეკვეთის სტატუსი აღარ იცვლება.")
    if body.status == "cancelled":
        try:
            cancel_order(db, request.app.state.payment_provider, order, by_admin=True, solana=request.app.state.solana)
        except OrderError as exc:
            raise HTTPException(exc.status_code, str(exc)) from exc
    else:
        if order["status"] == "awaiting_payment":
            raise HTTPException(409, "ბარათით გადახდა ჯერ არ დასრულებულა.")
        ts = now_iso()
        delivered_at = ts if body.status == "delivered" and not order["delivered_at"] else order["delivered_at"]
        # ნაღდი ფული კურიერთან: მიტანისას ითვლება გადახდილად
        payment_status = "paid" if (body.status == "delivered" and order["payment_method"] == "cash"
                                    and order["payment_status"] == "unpaid") else order["payment_status"]
        db.execute("UPDATE orders SET status = ?, delivered_at = ?, payment_status = ?, updated_at = ? WHERE id = ?",
                   (body.status, delivered_at, payment_status, ts, order_id))
    window = request.app.state.settings.refund_window_days
    return {"order": serialize_order(db, get_order(db, order_id), window, include_customer=True)}


# ---------- თანხის დაბრუნება ----------

@router.get("/refunds")
def admin_refunds(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute(
        "SELECT r.*, o.number AS order_number, o.payment_method, o.customer_name, o.phone"
        " FROM refund_requests r JOIN orders o ON o.id = r.order_id ORDER BY r.id DESC LIMIT 500").fetchall()
    return {"refunds": [{**serialize_refund(r), "order_number": r["order_number"],
                         "payment_method": r["payment_method"], "customer_name": r["customer_name"],
                         "phone": r["phone"]} for r in rows]}


class RefundDecision(BaseModel):
    note: str = Field(default="", max_length=300)


def _refund_or_404(db: sqlite3.Connection, refund_id: int) -> sqlite3.Row:
    refund = db.execute("SELECT * FROM refund_requests WHERE id = ?", (refund_id,)).fetchone()
    if refund is None:
        raise HTTPException(404, "მოთხოვნა ვერ მოიძებნა.")
    return refund


@router.post("/refunds/{refund_id}/approve")
def approve_refund(refund_id: int, body: RefundDecision, request: Request, db: sqlite3.Connection = Depends(get_db)):
    refund = _refund_or_404(db, refund_id)
    try:
        complete_refund_request(db, request.app.state.payment_provider, refund, body.note.strip(),
                                request.app.state.solana)
    except OrderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {"refund": serialize_refund(_refund_or_404(db, refund_id))}


@router.post("/refunds/{refund_id}/reject")
def reject_refund(refund_id: int, body: RefundDecision, db: sqlite3.Connection = Depends(get_db)):
    if len(body.note.strip()) < 3:
        raise HTTPException(422, "მიუთითე უარის მიზეზი, მომხმარებელი ამას ნახავს.")
    changed = db.execute(
        "UPDATE refund_requests SET status = 'rejected', admin_note = ?, resolved_at = ?"
        " WHERE id = ? AND status = 'requested'", (body.note.strip(), now_iso(), refund_id)).rowcount
    if not changed:
        raise HTTPException(409, "ეს მოთხოვნა უკვე დამუშავებულია.")
    return {"refund": serialize_refund(_refund_or_404(db, refund_id))}


# ---------- მომხმარებლები ----------

@router.get("/customers")
def admin_customers(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute(
        "SELECT u.id, u.name, u.email, u.phone, u.role, u.created_at,"
        " COUNT(o.id) AS orders_count,"
        " COALESCE(SUM(CASE WHEN o.payment_status IN ('paid', 'partially_refunded')"
        "   THEN o.total_minor - o.refunded_minor ELSE 0 END), 0) AS spent_minor,"
        " MAX(o.created_at) AS last_order_at,"
        " s.status AS subscription_status, s.current_period_end AS subscription_until, s.auto_renew"
        " FROM users u LEFT JOIN orders o ON o.user_id = u.id LEFT JOIN subscriptions s ON s.user_id = u.id"
        " GROUP BY u.id ORDER BY u.id DESC").fetchall()
    customers = []
    for row in rows:
        data = dict(row)
        data["is_member"] = data["subscription_status"] == "active" and bool(data["subscription_until"]) \
            and data["subscription_until"] > now_iso()
        customers.append(data)
    return {"customers": customers}


# ---------- მიტანა და გამოწერა ----------

class StoreSettingsBody(BaseModel):
    delivery_fee: float = Field(ge=0, le=1000)
    free_delivery_from: float = Field(default=0, ge=0, le=100000)
    subscription_enabled: bool = True
    subscription_price: float = Field(gt=0, le=1000)
    delivery_days: Optional[int] = Field(default=None, ge=0, le=60)
    solana_enabled: Optional[bool] = None
    solana_lamports_per_gel: Optional[int] = Field(default=None, ge=1, le=1_000_000_000)


def _settings_response(db: sqlite3.Connection) -> dict:
    return {"settings": get_store_settings(db)}


@router.get("/settings")
def admin_settings(db: sqlite3.Connection = Depends(get_db)):
    return _settings_response(db)


@router.put("/settings")
def save_settings(body: StoreSettingsBody, db: sqlite3.Connection = Depends(get_db)):
    # ფასის შეცვლა მოქმედებს ახალ გამოწერებზე; არსებულები ძველი ფასით გრძელდება (გამჭვირვალობისთვის)
    update_store_settings(db, {
        "delivery_fee_minor": round(body.delivery_fee * 100),
        "free_delivery_from_minor": round(body.free_delivery_from * 100),
        "subscription_enabled": body.subscription_enabled,
        "subscription_price_minor": round(body.subscription_price * 100),
        **({"delivery_days": body.delivery_days} if body.delivery_days is not None else {}),
        **({"solana_enabled": body.solana_enabled} if body.solana_enabled is not None else {}),
        **({"solana_lamports_per_gel": body.solana_lamports_per_gel}
           if body.solana_lamports_per_gel is not None else {}),
    })
    return _settings_response(db)


class SellerBody(BaseModel):
    """ინვოისის რეკვიზიტები."""
    model_config = ConfigDict(str_strip_whitespace=True)
    seller_name: str = Field(min_length=1, max_length=120)
    seller_tax_id: str = Field(default="", max_length=30)
    seller_address: str = Field(default="", max_length=200)
    seller_phone: str = Field(default="", max_length=40)
    seller_email: str = Field(default="", max_length=120)
    seller_bank: str = Field(default="", max_length=80)
    seller_iban: str = Field(default="", max_length=40)


@router.put("/settings/seller")
def save_seller(body: SellerBody, db: sqlite3.Connection = Depends(get_db)):
    values = body.model_dump()
    values["seller_iban"] = values["seller_iban"].replace(" ", "").upper()
    update_store_settings(db, {key: values[key] for key in SELLER_FIELDS})
    return _settings_response(db)


@router.get("/solana")
def solana_wallet_info(request: Request):
    """მაღაზიის devnet საფულე: მისამართი (რეესტრისთვის) და ბალანსი (დაბრუნების საკომისიოსთვის)."""
    sol = request.app.state.solana
    balance = sol.balance()
    return {"address": sol.address, "balance_lamports": balance, "network": "devnet",
            "explorer_url": f"https://explorer.solana.com/address/{sol.address}?cluster=devnet"}


@router.get("/subscriptions")
def admin_subscriptions(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute(
        "SELECT s.*, u.name, u.email, u.phone,"
        " (SELECT COALESCE(SUM(amount_minor - refunded_minor), 0) FROM subscription_payments p"
        "   WHERE p.subscription_id = s.id AND p.status IN ('Succeeded', 'PartialReturned', 'Returned')) AS paid_minor,"
        " (SELECT COUNT(*) FROM subscription_payments p WHERE p.subscription_id = s.id AND p.applied = 1) AS months"
        " FROM subscriptions s JOIN users u ON u.id = s.user_id"
        " WHERE s.status != 'pending' OR EXISTS (SELECT 1 FROM subscription_payments p WHERE p.subscription_id = s.id)"
        " ORDER BY s.updated_at DESC").fetchall()
    return {"subscriptions": [{
        "id": r["id"], "user": {"id": r["user_id"], "name": r["name"], "email": r["email"], "phone": r["phone"]},
        "status": r["status"], "is_member": subscription_is_active(r), "auto_renew": bool(r["auto_renew"]),
        "price_minor": r["price_minor"], "current_period_end": r["current_period_end"],
        "card_mask": r["card_mask"], "last_error": r["last_error"], "paid_minor": r["paid_minor"],
        "months": r["months"], "created_at": r["created_at"],
    } for r in rows]}


@router.post("/subscriptions/{subscription_id}/refund")
def admin_refund_subscription(subscription_id: int, request: Request, db: sqlite3.Connection = Depends(get_db)):
    try:
        amount = refund_subscription(db, request.app.state.payment_provider, subscription_id)
    except SubscriptionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {"refunded_minor": amount}


@router.post("/subscriptions/run-renewals")
def admin_run_renewals(request: Request, db: sqlite3.Connection = Depends(get_db)):
    """ვადაგასული გამოწერების განახლება ახლავე (სერვერი ამას ისედაც საათში ერთხელ აკეთებს)."""
    return run_renewals(db, request.app.state.payment_provider)


# ---------- პროდუქტები ----------

@router.get("/products")
def admin_products(db: sqlite3.Connection = Depends(get_db)):
    promotions = active_promotions(db, member=True)
    products = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return {"products": [serialize_product(db, p, promotions) for p in products]}


def _parse_price(raw: str) -> int:
    try:
        value = round(float(raw.replace(",", ".").strip()) * 100)
    except ValueError:
        raise HTTPException(422, "ფასი უნდა იყოს რიცხვი, მაგ. 25 ან 19.90.")
    if value <= 0 or value > 100_000_000:
        raise HTTPException(422, "ფასი უნდა იყოს 0-ზე მეტი.")
    return value


async def _save_images(request: Request, files: List[UploadFile]) -> List[str]:
    uploads = request.app.state.settings.uploads_dir / "products"
    uploads.mkdir(parents=True, exist_ok=True)
    saved = []
    for upload in files:
        if not upload.filename:
            continue
        data = await upload.read(MAX_IMAGE_BYTES + 1)
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(413, f"„{upload.filename}“ 5 მბ-ზე დიდია.")
        # გაფართოებას ფაილის შიგთავსით ვადგენთ და არა სახელით
        extension = next((ext for sig, ext in IMAGE_SIGNATURES.items() if data.startswith(sig)), None)
        if extension is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            extension = "webp"
        if extension is None:
            raise HTTPException(415, f"„{upload.filename}“: მხოლოდ JPG, PNG ან WEBP ფოტოა დაშვებული.")
        name = f"{secrets.token_hex(12)}.{extension}"
        (uploads / name).write_bytes(data)
        saved.append(f"uploads/products/{name}")
    return saved


def _delete_image_file(request: Request, path: str) -> None:
    if path.startswith("uploads/products/"):  # საწყისი ფოტოები (images/) არ იშლება
        target = request.app.state.settings.uploads_dir / "products" / path.rsplit("/", 1)[-1]
        target.unlink(missing_ok=True)


def _validated_fields(name: str, category: str, description: str):
    name, category, description = name.strip(), category.strip(), description.strip()
    if not 2 <= len(name) <= 120:
        raise HTTPException(422, "დასახელება 2-დან 120 სიმბოლომდე უნდა იყოს.")
    if not 2 <= len(category) <= 60:
        raise HTTPException(422, "კატეგორია 2-დან 60 სიმბოლომდე უნდა იყოს.")
    if len(description) > 2000:
        raise HTTPException(422, "აღწერა ძალიან გრძელია (მაქს. 2000 სიმბოლო).")
    return name, category, description


def _parse_stock(raw: str) -> Optional[int]:
    """ცარიელი = მარაგი არ აღირიცხება; სხვა შემთხვევაში 0-დან 100 000-მდე მთელი რიცხვი."""
    raw = raw.strip()
    if not raw:
        return None
    if not raw.isdigit() or int(raw) > 100_000:
        raise HTTPException(422, "მარაგი უნდა იყოს მთელი რიცხვი 0-დან 100 000-მდე (ან ცარიელი).")
    return int(raw)


@router.post("/products", status_code=201)
async def create_product(request: Request, name: str = Form(...), category: str = Form(...),
                         price: str = Form(...), description: str = Form(""), is_active: bool = Form(True), stock: str = Form(""),
                         images: List[UploadFile] = File(default=[]), db: sqlite3.Connection = Depends(get_db)):
    name, category, description = _validated_fields(name, category, description)
    price_minor = _parse_price(price)
    stock_count = _parse_stock(stock)
    if not [f for f in images if f.filename]:
        raise HTTPException(422, "დაამატე მინიმუმ ერთი ფოტო.")
    if len(images) > MAX_IMAGES_PER_PRODUCT:
        raise HTTPException(422, f"მაქსიმუმ {MAX_IMAGES_PER_PRODUCT} ფოტო.")
    paths = await _save_images(request, images)
    ts = now_iso()
    with transaction(db):
        product_id = db.execute(
            "INSERT INTO products (name, category, price_minor, description, is_active, stock, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (name, category, price_minor, description, int(is_active), stock_count, ts, ts)
        ).lastrowid
        db.executemany("INSERT INTO product_images (product_id, path, position) VALUES (?, ?, ?)",
                       [(product_id, path, i) for i, path in enumerate(paths)])
    product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    return {"product": serialize_product(db, product, active_promotions(db, member=True))}


@router.patch("/products/{product_id}")
async def update_product(product_id: int, request: Request, name: str = Form(...), category: str = Form(...),
                         price: str = Form(...), description: str = Form(""), is_active: bool = Form(True), stock: str = Form(""),
                         remove_images: str = Form(""), images: List[UploadFile] = File(default=[]),
                         db: sqlite3.Connection = Depends(get_db)):
    product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if product is None:
        raise HTTPException(404, "პროდუქტი ვერ მოიძებნა.")
    name, category, description = _validated_fields(name, category, description)
    price_minor = _parse_price(price)
    stock_count = _parse_stock(stock)
    existing = [r["path"] for r in db.execute(
        "SELECT path FROM product_images WHERE product_id = ? ORDER BY position, id", (product_id,))]
    to_remove = {p for p in remove_images.split("\n") if p in existing}
    new_files = [f for f in images if f.filename]
    remaining = [p for p in existing if p not in to_remove]
    if len(remaining) + len(new_files) == 0:
        raise HTTPException(422, "პროდუქტს მინიმუმ ერთი ფოტო უნდა ჰქონდეს.")
    if len(remaining) + len(new_files) > MAX_IMAGES_PER_PRODUCT:
        raise HTTPException(422, f"მაქსიმუმ {MAX_IMAGES_PER_PRODUCT} ფოტო.")
    added = await _save_images(request, new_files)
    with transaction(db):
        db.execute("UPDATE products SET name = ?, category = ?, price_minor = ?, description = ?, is_active = ?,"
                   " stock = ?, updated_at = ? WHERE id = ?",
                   (name, category, price_minor, description, int(is_active), stock_count, now_iso(), product_id))
        db.execute("DELETE FROM product_images WHERE product_id = ?", (product_id,))
        db.executemany("INSERT INTO product_images (product_id, path, position) VALUES (?, ?, ?)",
                       [(product_id, path, i) for i, path in enumerate(remaining + added)])
    for path in to_remove:
        _delete_image_file(request, path)
    product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    return {"product": serialize_product(db, product, active_promotions(db, member=True))}


@router.delete("/products/{product_id}")
def delete_product(product_id: int, request: Request, db: sqlite3.Connection = Depends(get_db)):
    paths = [r["path"] for r in db.execute("SELECT path FROM product_images WHERE product_id = ?", (product_id,))]
    # ძველ შეკვეთებში პროდუქტის სახელი და ფასი რჩება (order_items-ში ასლია)
    if not db.execute("DELETE FROM products WHERE id = ?", (product_id,)).rowcount:
        raise HTTPException(404, "პროდუქტი ვერ მოიძებნა.")
    for path in paths:
        _delete_image_file(request, path)
    return {"ok": True}


# ---------- აქციები ----------

class PromotionBody(BaseModel):
    title: str = Field(min_length=2, max_length=80)
    kind: Literal["percent", "fixed", "bundle"]
    percent: Optional[int] = Field(default=None, ge=1, le=90)
    amount: Optional[float] = Field(default=None, gt=0, le=100000)
    buy_quantity: Optional[int] = Field(default=None, ge=1, le=20)
    free_quantity: Optional[int] = Field(default=None, ge=1, le=20)
    product_id: Optional[int] = None
    category: Optional[str] = Field(default=None, max_length=60)
    starts_at: Optional[str] = None
    ends_at: Optional[str] = None
    is_active: bool = True
    members_only: bool = False

    @model_validator(mode="after")
    def check_kind_fields(self):
        if self.kind == "percent" and self.percent is None:
            raise ValueError("მიუთითე პროცენტი.")
        if self.kind == "fixed" and self.amount is None:
            raise ValueError("მიუთითე ფასდაკლების თანხა.")
        if self.kind == "bundle" and (self.buy_quantity is None or self.free_quantity is None):
            raise ValueError("მიუთითე რამდენი იყიდება და რამდენი ჩუქდება (მაგ. 2+1).")
        if self.product_id is not None and self.category:
            raise ValueError("აირჩიე ან პროდუქტი, ან კატეგორია.")
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("დასრულების თარიღი დაწყებაზე გვიან უნდა იყოს.")
        return self


def serialize_promotion(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["label"] = promotion_label(row)
    data["is_active"] = bool(row["is_active"])
    data["members_only"] = bool(row["members_only"])
    return data


@router.get("/promotions")
def admin_promotions(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT * FROM promotions ORDER BY id DESC").fetchall()
    return {"promotions": [serialize_promotion(r) for r in rows]}


def _utc_iso(value: Optional[str]) -> Optional[str]:
    """"2026-12-05T06:00:00.000Z" -> "2026-12-05T06:00:00+00:00" (ბაზაში ერთი ფორმატი, რომ შედარება სწორი იყოს)."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, "თარიღის ფორმატი არასწორია.")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _promotion_values(body: PromotionBody, db: sqlite3.Connection) -> tuple:
    if body.product_id is not None and not db.execute("SELECT 1 FROM products WHERE id = ?",
                                                      (body.product_id,)).fetchone():
        raise HTTPException(422, "პროდუქტი ვერ მოიძებნა.")
    return (
        body.title.strip(), body.kind,
        body.percent if body.kind == "percent" else None,
        round(body.amount * 100) if body.kind == "fixed" else None,
        body.buy_quantity if body.kind == "bundle" else None,
        body.free_quantity if body.kind == "bundle" else None,
        body.product_id, (body.category or "").strip() or None,
        _utc_iso(body.starts_at), _utc_iso(body.ends_at), int(body.is_active), int(body.members_only),
    )


@router.post("/promotions", status_code=201)
def create_promotion(body: PromotionBody, db: sqlite3.Connection = Depends(get_db)):
    promotion_id = db.execute(
        "INSERT INTO promotions (title, kind, percent, amount_minor, buy_quantity, free_quantity, product_id,"
        " category, starts_at, ends_at, is_active, members_only, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        _promotion_values(body, db) + (now_iso(),)).lastrowid
    return {"promotion": serialize_promotion(
        db.execute("SELECT * FROM promotions WHERE id = ?", (promotion_id,)).fetchone())}


@router.put("/promotions/{promotion_id}")
def update_promotion(promotion_id: int, body: PromotionBody, db: sqlite3.Connection = Depends(get_db)):
    changed = db.execute(
        "UPDATE promotions SET title = ?, kind = ?, percent = ?, amount_minor = ?, buy_quantity = ?,"
        " free_quantity = ?, product_id = ?, category = ?, starts_at = ?, ends_at = ?, is_active = ?,"
        " members_only = ? WHERE id = ?",
        _promotion_values(body, db) + (promotion_id,)).rowcount
    if not changed:
        raise HTTPException(404, "აქცია ვერ მოიძებნა.")
    return {"promotion": serialize_promotion(
        db.execute("SELECT * FROM promotions WHERE id = ?", (promotion_id,)).fetchone())}


@router.delete("/promotions/{promotion_id}")
def delete_promotion(promotion_id: int, db: sqlite3.Connection = Depends(get_db)):
    if not db.execute("DELETE FROM promotions WHERE id = ?", (promotion_id,)).rowcount:
        raise HTTPException(404, "აქცია ვერ მოიძებნა.")
    return {"ok": True}
