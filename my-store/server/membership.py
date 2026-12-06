"""მიტანის ფასი და გამოწერა (თვიური, ბარათით ავტომატური განახლებით).

გამოწერის ნაკადი (TBC E-Commerce):
  1. პირველი გადახდა: POST /v1/tpay/payments saveCard=true -> მომხმარებელი ბანკის გვერდზე იხდის,
     ბანკი ინახავს ბარათს და გვიბრუნებს recId-ს (ბარათის ნომერი ჩვენთან არასდროს მოდის).
  2. ყოველ თვე: POST /v1/tpay/payments/execution {recId, money, initiator: merchant} - მომხმარებლის გარეშე.
  3. განახლება ვერ ჩამოიჭრა -> past_due: უპირატესობები ჩერდება, 3 დღე დღეში ერთხელ ვცდით თავიდან,
     მერე expired. მომხმარებელს შეუძლია ახალი ბარათით თავიდან გამოიწეროს.
  4. გაუქმება: ავტომატური განახლება ჩერდება, უპირატესობები რჩება გადახდილი პერიოდის ბოლომდე,
     მერე შენახული ბარათი იშლება ბანკში.
"""
from __future__ import annotations

import calendar
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Optional

from .db import now_iso, transaction
from .payments import FINAL_TBC_STATUSES, PaymentError

RENEWAL_RETRY_HOURS = 20       # past_due: თავიდან ცდა დაახლოებით დღეში ერთხელ
RENEWAL_GRACE_DAYS = 3         # რამდენ დღეს ვცდით, სანამ გამოწერა საბოლოოდ დასრულდება

SETTING_TYPES = {
    "delivery_fee_minor": int,
    "free_delivery_from_minor": int,
    "delivery_days": int,
    "return_days": int,
    "solana_enabled": lambda v: v in ("1", "true", "True"),
    "solana_lamports_per_gel": int,
    "subscription_enabled": lambda v: v in ("1", "true", "True"),
    "subscription_price_minor": int,
}
# ინვოისის რეკვიზიტები (ტექსტი)
SELLER_FIELDS = ("seller_name", "seller_tax_id", "seller_address", "seller_phone", "seller_email",
                 "seller_bank", "seller_iban")
SETTING_TYPES.update({key: str for key in SELLER_FIELDS})


class SubscriptionError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


# ---------- პარამეტრები ----------

def get_store_settings(db: sqlite3.Connection) -> dict:
    raw = {row["key"]: row["value"] for row in db.execute("SELECT key, value FROM store_settings")}
    return {key: cast(raw.get(key, "" if cast is str else "0")) for key, cast in SETTING_TYPES.items()}


def update_store_settings(db: sqlite3.Connection, values: dict) -> None:
    with transaction(db):
        for key, value in values.items():
            if key not in SETTING_TYPES:
                continue
            if SETTING_TYPES[key] is str:
                stored = str(value or "").strip()
            else:
                stored = ("1" if value else "0") if isinstance(value, bool) else str(int(value))
            db.execute("INSERT INTO store_settings (key, value) VALUES (?, ?)"
                       " ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, stored))


def delivery_fee(store: dict, items_total_minor: int, member: bool) -> int:
    if member:
        return 0
    threshold = store["free_delivery_from_minor"]
    if threshold > 0 and items_total_minor >= threshold:
        return 0
    return max(store["delivery_fee_minor"], 0)


# ---------- დრო ----------

def _parse(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def add_month(moment: datetime) -> datetime:
    """31 იანვარი -> 28/29 თებერვალი: თვის ბოლო დღეზე ვჩერდებით."""
    year, month = (moment.year + 1, 1) if moment.month == 12 else (moment.year, moment.month + 1)
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


# ---------- წაკითხვა ----------

def get_subscription(db: sqlite3.Connection, user_id: int) -> Optional[sqlite3.Row]:
    return db.execute("SELECT * FROM subscriptions WHERE user_id = ?", (user_id,)).fetchone()


def subscription_is_active(subscription: Optional[sqlite3.Row], now: Optional[datetime] = None) -> bool:
    if subscription is None or subscription["status"] != "active":
        return False
    end = _parse(subscription["current_period_end"])
    return bool(end) and (now or _now()) < end


def is_member(db: sqlite3.Connection, user_id: Optional[int]) -> bool:
    return bool(user_id) and subscription_is_active(get_subscription(db, user_id))


def serialize_subscription(db: sqlite3.Connection, subscription: Optional[sqlite3.Row], store: dict) -> dict:
    active = subscription_is_active(subscription)
    data = {
        "enabled": store["subscription_enabled"],
        "price_minor": store["subscription_price_minor"],
        "status": subscription["status"] if subscription else None,
        "is_member": active,
        "auto_renew": bool(subscription["auto_renew"]) if subscription else False,
        "current_period_end": subscription["current_period_end"] if subscription else None,
        "card_mask": subscription["card_mask"] if subscription else None,
        "last_error": subscription["last_error"] if subscription else None,
        "member_since": None,
        "saved_minor": 0,
    }
    if subscription:
        data["price_minor"] = subscription["price_minor"] if active else store["subscription_price_minor"]
        first = db.execute("SELECT MIN(created_at) FROM subscription_payments WHERE subscription_id = ?"
                           " AND applied = 1", (subscription["id"],)).fetchone()[0]
        data["member_since"] = first
        # რამდენი დაზოგა: გამომწერად გაკეთებული შეკვეთების ფასდაკლება + მიტანის ფასი, რაც არ გადაიხადა
        saved = db.execute(
            "SELECT COALESCE(SUM(discount_minor), 0) FROM orders WHERE user_id = ? AND member_order = 1"
            " AND status != 'cancelled'", (subscription["user_id"],)).fetchone()[0]
        delivery_count = db.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id = ? AND member_order = 1 AND status != 'cancelled'",
            (subscription["user_id"],)).fetchone()[0]
        data["saved_minor"] = saved + delivery_count * store["delivery_fee_minor"]
    data["can_subscribe"] = store["subscription_enabled"] and not active
    data["can_cancel"] = active and data["auto_renew"]
    data["can_resume"] = active and not data["auto_renew"] and bool(subscription["rec_id"])
    return data


# ---------- გამოწერა: პირველი გადახდა ----------

def start_subscription(db: sqlite3.Connection, provider, user: sqlite3.Row, store: dict, public_url: str) -> str:
    if not store["subscription_enabled"]:
        raise SubscriptionError("გამოწერა ამჟამად გამორთულია.", 409)
    subscription = get_subscription(db, user["id"])
    if subscription_is_active(subscription):
        raise SubscriptionError("გამოწერა უკვე აქტიურია.", 409)
    price = store["subscription_price_minor"]
    ts = now_iso()
    with transaction(db):
        if subscription is None:
            subscription_id = db.execute(
                "INSERT INTO subscriptions (user_id, status, price_minor, created_at, updated_at)"
                " VALUES (?, 'pending', ?, ?, ?)", (user["id"], price, ts, ts)).lastrowid
        else:
            subscription_id = subscription["id"]
            db.execute("UPDATE subscriptions SET status = 'pending', price_minor = ?, last_error = NULL,"
                       " updated_at = ? WHERE id = ?", (price, ts, subscription_id))
    if subscription is not None and subscription["rec_id"]:
        _forget_card(db, provider, subscription)  # ახალი გადახდა ახალ ბარათს შეინახავს
    try:
        result = provider.create(
            reference=f"sub-{subscription_id}-{int(_now().timestamp())}", title="Subscription",
            description="Monthly subscription", amount_minor=price, save_card=True,
            return_url=f"{public_url}/payment-result.html?subscription=1",
            callback_url=f"{public_url}/api/payments/tbc/callback")
    except PaymentError as exc:
        raise SubscriptionError(f"ბანკთან დაკავშირება ვერ მოხერხდა: {exc}", 502) from exc
    db.execute(
        "INSERT INTO subscription_payments (subscription_id, kind, provider, pay_id, amount_minor, status,"
        " approval_url, created_at, updated_at) VALUES (?, 'initial', ?, ?, ?, ?, ?, ?, ?)",
        (subscription_id, provider.name, result["pay_id"], price, result["status"], result["approval_url"], ts, ts))
    return result["approval_url"]


def _apply_payment(db: sqlite3.Connection, payment: sqlite3.Row, result: dict) -> None:
    """წარმატებული ჩამოჭრა -> პერიოდი ერთი თვით გრძელდება (ერთხელ, applied დროშით)."""
    claimed = db.execute("UPDATE subscription_payments SET applied = 1 WHERE id = ? AND applied = 0",
                         (payment["id"],)).rowcount
    if not claimed:
        return
    subscription = db.execute("SELECT * FROM subscriptions WHERE id = ?", (payment["subscription_id"],)).fetchone()
    now = _now()
    end = _parse(subscription["current_period_end"])
    # დროზე განახლება: ახალი თვე ძველის ბოლოდან იწყება (ციკლი არ იწევს);
    # დაგვიანებით (past_due) ან თავიდან გამოწერისას: ახლიდან
    on_time = subscription["status"] == "active" and end and end > now - timedelta(hours=RENEWAL_RETRY_HOURS)
    start = end if on_time else now
    new_end = add_month(start)
    db.execute(
        "UPDATE subscriptions SET status = 'active', auto_renew = 1, current_period_start = ?,"
        " current_period_end = ?, rec_id = COALESCE(?, rec_id), card_mask = COALESCE(?, card_mask),"
        " last_error = NULL, updated_at = ? WHERE id = ?",
        (start.isoformat(), new_end.isoformat(), result.get("rec_id"), result.get("card_mask"), now_iso(),
         subscription["id"]))


def sync_subscription_payment(db: sqlite3.Connection, provider, pay_id: str) -> Optional[int]:
    """ბანკიდან სტატუსის წაკითხვა. აბრუნებს subscription_id-ს ან None-ს (თუ ეს გამოწერის გადახდა არაა)."""
    payment = db.execute("SELECT * FROM subscription_payments WHERE pay_id = ?", (pay_id,)).fetchone()
    if payment is None:
        return None
    if payment["provider"] != provider.name:
        return payment["subscription_id"]
    try:
        result = provider.get_status(pay_id)
    except PaymentError:
        return payment["subscription_id"]
    status = result.get("status") or payment["status"]
    with transaction(db):
        db.execute("UPDATE subscription_payments SET status = ?, result_code = ?, updated_at = ? WHERE id = ?",
                   (status, result.get("result_code"), now_iso(), payment["id"]))
        if status == "Succeeded":
            _apply_payment(db, payment, result)
        elif status in FINAL_TBC_STATUSES and payment["kind"] == "initial":
            db.execute("UPDATE subscriptions SET last_error = ?, updated_at = ? WHERE id = ? AND status = 'pending'",
                       ("გადახდა ვერ შესრულდა", now_iso(), payment["subscription_id"]))
        elif status in FINAL_TBC_STATUSES and not payment["applied"]:
            db.execute("UPDATE subscriptions SET status = 'past_due', last_error = ?, updated_at = ?"
                       " WHERE id = ? AND status = 'active'",
                       ("ბარათიდან თანხა ვერ ჩამოიჭრა", now_iso(), payment["subscription_id"]))
    return payment["subscription_id"]


def refresh_pending_subscription(db: sqlite3.Connection, provider, user_id: int) -> None:
    """ლოკალურად ბანკის callback ვერ მოდის: დაუსრულებელ გადახდას თავად ვამოწმებთ."""
    rows = db.execute(
        "SELECT p.pay_id FROM subscription_payments p JOIN subscriptions s ON s.id = p.subscription_id"
        " WHERE s.user_id = ? AND p.applied = 0 AND p.status NOT IN ('Failed', 'Expired', 'Returned')"
        " ORDER BY p.id DESC LIMIT 3", (user_id,)).fetchall()
    for row in rows:
        sync_subscription_payment(db, provider, row["pay_id"])


# ---------- გაუქმება / აღდგენა ----------

def cancel_subscription(db: sqlite3.Connection, user_id: int) -> None:
    changed = db.execute("UPDATE subscriptions SET auto_renew = 0, updated_at = ? WHERE user_id = ?"
                         " AND status = 'active' AND auto_renew = 1", (now_iso(), user_id)).rowcount
    if not changed:
        raise SubscriptionError("აქტიური გამოწერა ვერ მოიძებნა.", 409)


def resume_subscription(db: sqlite3.Connection, user_id: int) -> None:
    subscription = get_subscription(db, user_id)
    if not subscription_is_active(subscription) or not subscription["rec_id"]:
        raise SubscriptionError("გამოწერის აღდგენა შეუძლებელია, გამოიწერე თავიდან.", 409)
    db.execute("UPDATE subscriptions SET auto_renew = 1, updated_at = ? WHERE id = ?", (now_iso(), subscription["id"]))


def _forget_card(db: sqlite3.Connection, provider, subscription: sqlite3.Row) -> None:
    """შენახული ბარათის წაშლა ბანკში (თუ ვერ მოხერხდა, ბანკი მაინც შლის ვადის გასვლისას)."""
    if subscription["rec_id"]:
        try:
            provider.delete_card(subscription["rec_id"])
        except PaymentError:
            pass
    db.execute("UPDATE subscriptions SET rec_id = NULL, updated_at = ? WHERE id = ?", (now_iso(), subscription["id"]))


def _expire(db: sqlite3.Connection, provider, subscription: sqlite3.Row) -> None:
    db.execute("UPDATE subscriptions SET status = 'expired', auto_renew = 0, updated_at = ? WHERE id = ?",
               (now_iso(), subscription["id"]))
    _forget_card(db, provider, subscription)


# ---------- ავტომატური განახლება ----------

def run_renewals(db: sqlite3.Connection, provider, now: Optional[datetime] = None) -> dict:
    """ვადაგასულ გამოწერებს ბარათიდან ვაგრძელებთ. სერვერი ამას საათში ერთხელ უშვებს."""
    now = now or _now()
    summary = {"renewed": 0, "failed": 0, "expired": 0}
    due = db.execute("SELECT * FROM subscriptions WHERE status IN ('active', 'past_due')"
                     " AND current_period_end <= ?", (now.isoformat(),)).fetchall()
    for subscription in due:
        end = _parse(subscription["current_period_end"])
        # წინა ჩამოჭრა ჯერ მუშავდება ბანკში: ჯერ მისი შედეგი
        unsettled = db.execute(
            "SELECT pay_id FROM subscription_payments WHERE subscription_id = ? AND kind = 'renewal'"
            " AND applied = 0 AND status NOT IN ('Succeeded', 'Failed', 'Expired', 'Returned', 'PartialReturned')",
            (subscription["id"],)).fetchone()
        if unsettled:
            sync_subscription_payment(db, provider, unsettled["pay_id"])
            continue
        if not subscription["auto_renew"] or not subscription["rec_id"]:
            _expire(db, provider, subscription)
            summary["expired"] += 1
            continue
        if now - end > timedelta(days=RENEWAL_GRACE_DAYS):
            _expire(db, provider, subscription)
            summary["expired"] += 1
            continue
        last_attempt = _parse(subscription["last_attempt_at"])
        if subscription["status"] == "past_due" and last_attempt and now - last_attempt < timedelta(hours=RENEWAL_RETRY_HOURS):
            continue
        # ერთდროულად ორი პროცესი ერთსა და იმავე გამოწერას ორჯერ ვერ ჩამოჭრის
        claimed = db.execute(
            "UPDATE subscriptions SET last_attempt_at = ? WHERE id = ? AND last_attempt_at IS ?",
            (now.isoformat(), subscription["id"], subscription["last_attempt_at"])).rowcount
        if not claimed:
            continue
        price = subscription["price_minor"]
        try:
            result = provider.charge_saved(
                rec_id=subscription["rec_id"], amount_minor=price,
                reference=f"sub-{subscription['id']}-{int(now.timestamp())}")
        except PaymentError as exc:
            result = {"pay_id": None, "status": "Failed", "result_code": str(exc)[:200]}
        ts = now_iso()
        with transaction(db):
            if result.get("pay_id"):
                payment_id = db.execute(
                    "INSERT INTO subscription_payments (subscription_id, kind, provider, pay_id, amount_minor,"
                    " status, result_code, created_at, updated_at) VALUES (?, 'renewal', ?, ?, ?, ?, ?, ?, ?)",
                    (subscription["id"], provider.name, result["pay_id"], price, result["status"],
                     result.get("result_code"), ts, ts)).lastrowid
                payment = db.execute("SELECT * FROM subscription_payments WHERE id = ?", (payment_id,)).fetchone()
            if result["status"] == "Succeeded":
                _apply_payment(db, payment, result)
                summary["renewed"] += 1
            elif result["status"] in FINAL_TBC_STATUSES:
                db.execute("UPDATE subscriptions SET status = 'past_due', last_error = ?, updated_at = ? WHERE id = ?",
                           ("ბარათიდან თანხა ვერ ჩამოიჭრა" + (f" ({result['result_code']})" if result.get("result_code") else ""),
                            ts, subscription["id"]))
                summary["failed"] += 1
    return summary


# ---------- ადმინი: თანხის დაბრუნება ----------

def refund_subscription(db: sqlite3.Connection, provider, subscription_id: int) -> int:
    """ბოლო ჩამოჭრილ თანხას აბრუნებს და გამოწერას მაშინვე ასრულებს. აბრუნებს დაბრუნებულ თანხას."""
    subscription = db.execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
    if subscription is None:
        raise SubscriptionError("გამოწერა ვერ მოიძებნა.", 404)
    payment = db.execute(
        "SELECT * FROM subscription_payments WHERE subscription_id = ? AND status IN ('Succeeded', 'PartialReturned')"
        " AND refunded_minor < amount_minor ORDER BY id DESC LIMIT 1", (subscription_id,)).fetchone()
    if payment is None:
        raise SubscriptionError("დასაბრუნებელი გადახდა ვერ მოიძებნა.", 409)
    amount = payment["amount_minor"] - payment["refunded_minor"]
    # ჯერ ვნიშნავთ (ორჯერ რომ არ დაბრუნდეს), მერე ბანკი ტრანზაქციის გარეთ
    claimed = db.execute("UPDATE subscription_payments SET refunded_minor = amount_minor WHERE id = ?"
                         " AND refunded_minor = ?", (payment["id"], payment["refunded_minor"])).rowcount
    if not claimed:
        raise SubscriptionError("ეს გადახდა უკვე მუშავდება.", 409)
    try:
        result = provider.refund(payment["pay_id"], amount)
    except PaymentError as exc:
        db.execute("UPDATE subscription_payments SET refunded_minor = ? WHERE id = ?",
                   (payment["refunded_minor"], payment["id"]))
        raise SubscriptionError(f"ბანკმა თანხის დაბრუნება ვერ შეასრულა: {exc}", 502) from exc
    ts = now_iso()
    db.execute("UPDATE subscription_payments SET status = ?, updated_at = ? WHERE id = ?",
               (result.get("status") or "Returned", ts, payment["id"]))
    db.execute("UPDATE subscriptions SET current_period_end = ? WHERE id = ?", (ts, subscription_id))
    _expire(db, provider, subscription)
    return amount
