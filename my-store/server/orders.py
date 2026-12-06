"""შეკვეთების ლოგიკა: შექმნა, ბარათით გადახდა, სტატუსის სინქრონიზაცია, გაუქმება და თანხის დაბრუნება."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from .db import now_iso, transaction
from .payments import FINAL_TBC_STATUSES, TBC_TO_PAYMENT_STATUS, PaymentError
from .pricing import PricedLine

ORDER_STATUSES = ("awaiting_payment", "new", "confirmed", "delivering", "delivered", "cancelled")
# მომხმარებელს შეუძლია თავად გააუქმოს, სანამ კურიერი არ გამოსულა
USER_CANCELLABLE = ("awaiting_payment", "new", "confirmed")


class OrderError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


# ---------- წაკითხვა ----------

def get_order(db: sqlite3.Connection, order_id: int) -> Optional[sqlite3.Row]:
    return db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()


def serialize_order(db: sqlite3.Connection, order: sqlite3.Row, refund_window_days: int,
                    include_customer: bool = False) -> dict:
    items = db.execute("SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (order["id"],)).fetchall()
    refunds = db.execute("SELECT * FROM refund_requests WHERE order_id = ? ORDER BY id DESC",
                         (order["id"],)).fetchall()
    data = {
        "id": order["id"],
        "number": order["number"],
        "status": order["status"],
        "payment_method": order["payment_method"],
        "payment_status": order["payment_status"],
        "subtotal_minor": order["subtotal_minor"],
        "discount_minor": order["discount_minor"],
        "delivery_fee_minor": order["delivery_fee_minor"],
        "member_order": bool(order["member_order"]),
        "total_minor": order["total_minor"],
        "refunded_minor": order["refunded_minor"],
        "created_at": order["created_at"],
        "delivered_at": order["delivered_at"],
        "customer": {"name": order["customer_name"], "phone": order["phone"]},
        "address": {
            "city": order["city"], "street": order["street"], "house_number": order["house_number"],
            "details": order["address_details"], "door_code": order["door_code"],
            "lat": order["lat"], "lng": order["lng"],
        },
        "items": [{
            "id": item["id"], "product_id": item["product_id"], "name": item["name"],
            "unit_price_minor": item["unit_price_minor"], "quantity": item["quantity"],
            "discount_minor": item["discount_minor"], "total_minor": item["total_minor"],
            "promotion_title": item["promotion_title"], "refunded_quantity": item["refunded_quantity"],
        } for item in items],
        "refund_requests": [serialize_refund(row) for row in refunds],
        "can_cancel": order["status"] in USER_CANCELLABLE,
        "can_pay": order["status"] == "awaiting_payment" and order["payment_method"] == "card",
        "can_request_refund": can_request_refund(order, refunds, refund_window_days),
        "refund_deadline": refund_deadline(order, refund_window_days),
    }
    if include_customer:
        user = db.execute("SELECT id, name, email, phone FROM users WHERE id = ?", (order["user_id"],)).fetchone()
        data["account"] = dict(user) if user else None
        data["payments"] = [dict(row) for row in db.execute(
            "SELECT pay_id, provider, amount_minor, status, result_code, created_at FROM payments"
            " WHERE order_id = ? ORDER BY id DESC", (order["id"],))]
    return data


def serialize_refund(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "order_id": row["order_id"], "reason": row["reason"],
            "amount_minor": row["amount_minor"], "items": json.loads(row["items_json"]),
            "status": row["status"], "admin_note": row["admin_note"], "error": row["error"],
            "created_at": row["created_at"], "resolved_at": row["resolved_at"]}


def refund_deadline(order: sqlite3.Row, window_days: int) -> Optional[str]:
    if not order["delivered_at"]:
        return None
    return (datetime.fromisoformat(order["delivered_at"]) + timedelta(days=window_days)).isoformat()


def can_request_refund(order: sqlite3.Row, refunds: List[sqlite3.Row], window_days: int) -> bool:
    if order["status"] != "delivered" or order["payment_status"] not in ("paid", "partially_refunded"):
        return False
    if any(r["status"] in ("requested", "processing") for r in refunds):
        return False
    deadline = refund_deadline(order, window_days)
    return bool(deadline) and datetime.now(timezone.utc) < datetime.fromisoformat(deadline)


# ---------- შექმნა ----------

def create_order(db: sqlite3.Connection, *, user_id: int, lines: List[PricedLine], payment_method: str,
                 contact: dict, address: dict, delivery_fee_minor: int = 0, member: bool = False,
                 expected_solana_payer: Optional[str] = None) -> int:
    subtotal = sum(line.unit_price_minor * line.quantity for line in lines)
    discount = sum(line.discount_minor for line in lines)
    total = subtotal - discount + delivery_fee_minor
    ts = now_iso()
    prepaid = payment_method in ("card", "solana")
    status = "awaiting_payment" if prepaid else "new"
    payment_status = "pending" if prepaid else "unpaid"
    with transaction(db):
        for line in lines:  # მარაგი ატომურად: ორი ერთდროული შეკვეთა ბოლო ცალს ორჯერ ვერ იყიდის
            if not db.execute("UPDATE products SET stock = stock - ? WHERE id = ? AND (stock IS NULL OR stock >= ?)",
                              (line.quantity, line.product_id, line.quantity)).rowcount:
                raise OrderError(f"„{line.name}“ მარაგში საკმარისი რაოდენობით აღარ არის.", 409)
        number = db.execute("SELECT COALESCE(MAX(number), 1000) + 1 FROM orders").fetchone()[0]
        order_id = db.execute(
            "INSERT INTO orders (number, user_id, status, payment_method, payment_status, subtotal_minor,"
            " discount_minor, delivery_fee_minor, member_order, total_minor, customer_name, phone, city, street,"
            " house_number, address_details, door_code, lat, lng, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (number, user_id, status, payment_method, payment_status, subtotal, discount, delivery_fee_minor,
             int(member), total,
             contact["name"], contact["phone"], address["city"], address["street"], address["house_number"],
             address.get("details", ""), address.get("door_code", ""), address.get("lat"), address.get("lng"),
             ts, ts)).lastrowid
        if expected_solana_payer:
            db.execute("UPDATE orders SET expected_solana_payer = ? WHERE id = ?", (expected_solana_payer, order_id))
        db.executemany(
            "INSERT INTO order_items (order_id, product_id, name, unit_price_minor, quantity, discount_minor,"
            " total_minor, promotion_title) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(order_id, line.product_id, line.name, line.unit_price_minor, line.quantity, line.discount_minor,
              line.total_minor, line.promotion_title) for line in lines])
    return order_id


# ---------- ბარათით გადახდა ----------

def start_card_payment(db: sqlite3.Connection, provider, order: sqlite3.Row, public_url: str) -> str:
    """ქმნის ბანკში გადახდას და აბრუნებს ბანკის გვერდის მისამართს."""
    if order["status"] != "awaiting_payment" or order["payment_method"] != "card":
        raise OrderError("ეს შეკვეთა ბარათით გადახდას აღარ საჭიროებს.")
    try:
        result = provider.create(
            reference=f"order-{order['number']}", title=f"Order {order['number']}",
            description=f"Order #{order['number']}", amount_minor=order["total_minor"],
            shipping_minor=order["delivery_fee_minor"],
            return_url=f"{public_url}/payment-result.html?order={order['id']}",
            callback_url=f"{public_url}/api/payments/tbc/callback")
    except PaymentError as exc:
        raise OrderError(f"ბანკთან დაკავშირება ვერ მოხერხდა: {exc}", 502) from exc
    ts = now_iso()
    db.execute(
        "INSERT INTO payments (order_id, provider, pay_id, amount_minor, status, approval_url, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (order["id"], provider.name, result["pay_id"], order["total_minor"], result["status"],
         result["approval_url"], ts, ts))
    db.execute("UPDATE orders SET payment_status = 'pending', updated_at = ? WHERE id = ?", (ts, order["id"]))
    return result["approval_url"]


def sync_payment(db: sqlite3.Connection, provider, pay_id: str) -> Optional[int]:
    """ბანკიდან სტატუსის წაკითხვა და შეკვეთის განახლება. აბრუნებს order_id-ს."""
    payment = db.execute("SELECT * FROM payments WHERE pay_id = ?", (pay_id,)).fetchone()
    if payment is None:
        return None
    if payment["provider"] != provider.name:
        return payment["order_id"]
    try:
        result = provider.get_status(pay_id)
    except PaymentError:
        return payment["order_id"]
    tbc_status = result.get("status") or payment["status"]
    ts = now_iso()
    with transaction(db):
        db.execute("UPDATE payments SET status = ?, result_code = ?, updated_at = ? WHERE id = ?",
                   (tbc_status, result.get("result_code"), ts, payment["id"]))
        order = get_order(db, payment["order_id"])
        if order["status"] != "awaiting_payment":
            return order["id"]
        if tbc_status == "Succeeded":
            db.execute("UPDATE orders SET status = 'new', payment_status = 'paid', updated_at = ? WHERE id = ?",
                       (ts, order["id"]))
        elif tbc_status in FINAL_TBC_STATUSES:
            db.execute("UPDATE orders SET payment_status = 'failed', updated_at = ? WHERE id = ?",
                       (ts, order["id"]))
    return payment["order_id"]


def confirm_solana_payment(db: sqlite3.Connection, solana, order: sqlite3.Row, signature: str,
                           lamports_per_gel: int) -> None:
    """Solana devnet: მყიდველის ტრანზაქციის შემოწმება ქსელში და შეკვეთის გადახდილად მონიშვნა."""
    from .solana_pay import SolanaPayError, lamports_for, memo_for
    if order["payment_method"] != "solana" or order["status"] != "awaiting_payment":
        raise OrderError("ეს შეკვეთა Solana-თი გადახდას არ ელოდება.", 409)
    signature = signature.strip()
    if db.execute("SELECT 1 FROM payments WHERE pay_id = ?", (signature,)).fetchone():
        raise OrderError("ეს ტრანზაქცია უკვე გამოყენებულია.", 409)
    expected = lamports_for(order["total_minor"], lamports_per_gel)
    try:
        paid = solana.verify_payment(signature, lamports=expected, memo=memo_for(order["number"]),
                                    expected_payer=order["expected_solana_payer"])
    except SolanaPayError as exc:
        raise OrderError(str(exc), 422) from exc
    ts = now_iso()
    with transaction(db):
        changed = db.execute("UPDATE orders SET status = 'new', payment_status = 'paid', updated_at = ?"
                             " WHERE id = ? AND status = 'awaiting_payment'", (ts, order["id"])).rowcount
        if not changed:
            raise OrderError("ეს შეკვეთა უკვე გადახდილია.", 409)
        db.execute("INSERT INTO payments (order_id, provider, pay_id, amount_minor, status, payer, lamports,"
                   " created_at, updated_at) VALUES (?, 'solana', ?, ?, 'Succeeded', ?, ?, ?, ?)",
                   (order["id"], signature, order["total_minor"], paid["from"], paid["lamports"], ts, ts))


def refresh_pending_payment(db: sqlite3.Connection, provider, order: sqlite3.Row) -> sqlite3.Row:
    """თუ ბანკის callback ჯერ არ მოსულა (მაგ. ლოკალურ სერვერზე), სტატუსს თავად ვკითხულობთ."""
    if order["status"] != "awaiting_payment":
        return order
    payment = db.execute("SELECT pay_id FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1",
                         (order["id"],)).fetchone()
    if payment:
        sync_payment(db, provider, payment["pay_id"])
    return get_order(db, order["id"])


# ---------- თანხის დაბრუნება ----------

def _paid_payment(db: sqlite3.Connection, order_id: int) -> Optional[sqlite3.Row]:
    return db.execute(
        "SELECT * FROM payments WHERE order_id = ? AND status IN ('Succeeded', 'PartialReturned')"
        " ORDER BY id DESC LIMIT 1", (order_id,)).fetchone()


def return_money(db: sqlite3.Connection, provider, order: sqlite3.Row, amount_minor: int, solana=None) -> None:
    """ბარათზე: TBC cancel. ნაღდზე: თანხას კურიერი/ოპერატორი აბრუნებს ხელით, აქ მხოლოდ ვინიშნავთ.
    ბანკს ტრანზაქციის გარეთ ვიძახებთ, რომ ბაზა ქსელის ლოდინში არ დაიბლოკოს."""
    if amount_minor <= 0:
        return
    remaining = order["total_minor"] - order["refunded_minor"]
    if amount_minor > remaining:
        raise OrderError("დასაბრუნებელი თანხა აღემატება გადახდილს.")
    ts = now_iso()
    if order["payment_method"] == "solana":
        from .solana_pay import SolanaPayError
        payment = _paid_payment(db, order["id"])
        if payment is None or not solana:
            raise OrderError("გადახდილი ტრანზაქცია ვერ მოიძებნა.")
        lamports = payment["lamports"] * amount_minor // payment["amount_minor"]
        try:
            solana.refund(payment["payer"], lamports, f"yvelaferi:refund:{order['number']}:{payment['pay_id'][:16]}")
        except SolanaPayError as exc:
            raise OrderError(f"Solana-ზე თანხის დაბრუნება ვერ მოხერხდა: {exc}", 502) from exc
        full = order["refunded_minor"] + amount_minor >= order["total_minor"]
        db.execute("UPDATE payments SET status = ?, updated_at = ? WHERE id = ?",
                   ("Returned" if full else "PartialReturned", ts, payment["id"]))
    elif order["payment_method"] == "card":
        payment = _paid_payment(db, order["id"])
        if payment is None:
            raise OrderError("გადახდილი ტრანზაქცია ვერ მოიძებნა.")
        try:
            result = provider.refund(payment["pay_id"], amount_minor)
        except PaymentError as exc:
            raise OrderError(f"ბანკმა თანხის დაბრუნება ვერ შეასრულა: {exc}", 502) from exc
        db.execute("UPDATE payments SET status = ?, updated_at = ? WHERE id = ?",
                   (result.get("status") or payment["status"], ts, payment["id"]))
    refunded = order["refunded_minor"] + amount_minor
    payment_status = "refunded" if refunded >= order["total_minor"] else "partially_refunded"
    db.execute("UPDATE orders SET refunded_minor = ?, payment_status = ?, updated_at = ? WHERE id = ?",
               (refunded, payment_status, ts, order["id"]))


def restore_stock(db: sqlite3.Connection, order_id: int) -> None:
    db.execute("UPDATE products SET stock = stock + (SELECT COALESCE(SUM(quantity), 0) FROM order_items"
               " WHERE order_id = ? AND product_id = products.id) WHERE stock IS NOT NULL"
               " AND id IN (SELECT product_id FROM order_items WHERE order_id = ?)", (order_id, order_id))


def cancel_order(db: sqlite3.Connection, provider, order: sqlite3.Row, *, by_admin: bool, solana=None) -> None:
    allowed = ORDER_STATUSES[:-1] if by_admin else USER_CANCELLABLE
    previous_status = order["status"]
    placeholders = ",".join("?" for _ in allowed)
    # ჯერ ატომურად ვნიშნავთ გაუქმებულად: ორი ერთდროული მოთხოვნა ფულს ორჯერ ვერ დააბრუნებს
    changed = db.execute(f"UPDATE orders SET status = 'cancelled', updated_at = ? WHERE id = ? AND status IN ({placeholders})",
                         (now_iso(), order["id"], *allowed)).rowcount
    if not changed:
        raise OrderError("ამ ეტაპზე შეკვეთის გაუქმება აღარ შეიძლება. მოითხოვე თანხის დაბრუნება მიღების შემდეგ.")
    if previous_status != "delivered":  # ნივთი მაღაზიაშია: მარაგში ბრუნდება
        restore_stock(db, order["id"])
    if order["payment_status"] in ("paid", "partially_refunded") and (order["payment_method"] in ("card", "solana")
                                                                      or by_admin):
        try:
            return_money(db, provider, order, order["total_minor"] - order["refunded_minor"], solana)
        except OrderError:
            db.execute("UPDATE orders SET status = ? WHERE id = ?", (previous_status, order["id"]))
            if previous_status != "delivered":
                db.execute("UPDATE products SET stock = stock - (SELECT COALESCE(SUM(quantity), 0) FROM order_items"
                           " WHERE order_id = ? AND product_id = products.id) WHERE stock IS NOT NULL"
                           " AND id IN (SELECT product_id FROM order_items WHERE order_id = ?)", (order["id"], order["id"]))
            raise
    ts = now_iso()
    db.execute("UPDATE orders SET payment_status = CASE WHEN payment_status IN ('unpaid', 'pending') THEN 'failed'"
               " ELSE payment_status END, updated_at = ? WHERE id = ?", (ts, order["id"]))
    db.execute("UPDATE refund_requests SET status = 'rejected', admin_note = 'შეკვეთა გაუქმდა', resolved_at = ?"
               " WHERE order_id = ? AND status = 'requested'", (ts, order["id"]))


def refund_amount_for_items(db: sqlite3.Connection, order: sqlite3.Row, requested: Dict[int, int]) -> List[dict]:
    """requested: {order_item_id: quantity}. აბრუნებს ხაზებს თანხით.

    ფასდაკლება ცალებზე თანაბრად ნაწილდება; ბოლო ცალი "ნაშთს" იღებს, ასე სრული დაბრუნება ზუსტად ჯამს უდრის.
    მიტანის საფასური ჩაბარებული შეკვეთის დაბრუნებისას არ ბრუნდება (მომსახურება შესრულდა);
    მიტანამდე გაუქმებისას ბრუნდება სრული თანხა, მიტანის ჩათვლით.
    """
    lines = []
    for item_id, quantity in requested.items():
        item = db.execute("SELECT * FROM order_items WHERE id = ? AND order_id = ?",
                          (item_id, order["id"])).fetchone()
        if item is None:
            raise OrderError("შეკვეთაში ასეთი პროდუქტი არ არის.")
        available = item["quantity"] - item["refunded_quantity"]
        if quantity <= 0 or quantity > available:
            raise OrderError(f"„{item['name']}“: დასაბრუნებლად ხელმისაწვდომია {available} ცალი.")
        already = item["refunded_quantity"]
        amount = (item["total_minor"] * (already + quantity) // item["quantity"]
                  - item["total_minor"] * already // item["quantity"])
        lines.append({"item_id": item_id, "name": item["name"], "quantity": quantity, "amount_minor": amount})
    if not lines:
        raise OrderError("აირჩიე მინიმუმ ერთი პროდუქტი.")
    return lines


def complete_refund_request(db: sqlite3.Connection, provider, refund: sqlite3.Row, admin_note: str,
                            solana=None) -> None:
    """ადმინის დადასტურება: ჯერ ვნიშნავთ "processing", რომ ორჯერ არ დაბრუნდეს, მერე ბანკი, მერე დასრულება."""
    ts = now_iso()
    changed = db.execute("UPDATE refund_requests SET status = 'processing' WHERE id = ? AND status = 'requested'",
                         (refund["id"],)).rowcount
    if not changed:
        raise OrderError("ეს მოთხოვნა უკვე დამუშავებულია.", 409)
    order = get_order(db, refund["order_id"])
    try:
        return_money(db, provider, order, refund["amount_minor"], solana)  # ბანკის გამოძახება ტრანზაქციის გარეთ
    except OrderError as exc:
        db.execute("UPDATE refund_requests SET status = 'requested', error = ? WHERE id = ?",
                   (str(exc), refund["id"]))
        raise
    with transaction(db):
        for line in json.loads(refund["items_json"]):
            db.execute("UPDATE order_items SET refunded_quantity = refunded_quantity + ? WHERE id = ?",
                       (line["quantity"], line["item_id"]))
        db.execute("UPDATE refund_requests SET status = 'refunded', admin_note = ?, error = NULL,"
                   " resolved_at = ? WHERE id = ?", (admin_note, ts, refund["id"]))
