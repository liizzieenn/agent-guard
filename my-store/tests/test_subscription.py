"""მიტანის საფასური და გამოწერა: უფასო მიტანა, გამომწერების აქციები, ავტომატური განახლება, გაუქმება."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from server.membership import add_month, run_renewals
from tests.test_store_api import admin_client, app, client_for, pay_on_mock_bank, place  # noqa: F401


def subscribe(client):
    r = client.post("/api/subscription")
    assert r.status_code == 200, r.text
    redirect = pay_on_mock_bank(client, r.json()["payment_url"])
    assert redirect.status_code == 303 and "subscription=1" in redirect.headers["location"]
    return client.get("/api/subscription").json()["subscription"]


def db_of(app):
    conn = sqlite3.connect(str(app.state.settings.database_path))
    conn.row_factory = sqlite3.Row
    return conn


def expire_period(app, user_email, when):
    """გამოწერის პერიოდს "ვაბერებთ", რომ განახლების დრო დადგეს."""
    with db_of(app) as conn:
        conn.execute("UPDATE subscriptions SET current_period_end = ? WHERE user_id ="
                     " (SELECT id FROM users WHERE email = ?)", (when.isoformat(), user_email))


def renew(app, now=None):
    conn = db_of(app)
    conn.isolation_level = None
    try:
        return run_renewals(conn, app.state.payment_provider, now=now)
    finally:
        conn.close()


def test_delivery_fee_and_free_threshold(app):
    admin = admin_client(app)
    guest = TestClient(app)
    quote = guest.post("/api/cart/quote", json={"items": [{"product_id": 6, "quantity": 1}]}).json()
    assert quote["delivery_fee_minor"] == 500 and quote["total_minor"] == 300 + 500
    assert quote["member_savings_minor"] == 500  # გამოწერით მიტანა უფასო იქნებოდა

    r = admin.put("/api/admin/settings", json={"delivery_fee": 4, "free_delivery_from": 100,
                                               "subscription_enabled": True, "subscription_price": 9.99})
    assert r.status_code == 200 and r.json()["settings"]["delivery_fee_minor"] == 400
    cheap = guest.post("/api/cart/quote", json={"items": [{"product_id": 6, "quantity": 1}]}).json()
    assert cheap["delivery_fee_minor"] == 400
    big = guest.post("/api/cart/quote", json={"items": [{"product_id": 2, "quantity": 2}]}).json()
    assert big["delivery_fee_minor"] == 0  # 170 ₾ > 100 ₾ ზღვარი
    assert TestClient(app).put("/api/admin/settings", json={"delivery_fee": 0, "subscription_price": 1}).status_code == 401


def test_subscription_gives_free_delivery_and_member_promotions(app):
    admin = admin_client(app)
    r = admin.post("/api/admin/promotions", json={"title": "გამომწერებს -10%", "kind": "percent", "percent": 10,
                                                  "members_only": True})
    assert r.status_code == 201 and r.json()["promotion"]["members_only"]

    user = client_for(app, "member@shop.ge")
    info = user.get("/api/subscription").json()
    assert info["subscription"]["can_subscribe"] and info["subscription"]["price_minor"] == 999
    # არაგამომწერი: აქცია მხოლოდ "ტიზერად" ჩანს, ფასზე არ მოქმედებს
    product = next(p for p in user.get("/api/products").json()["products"] if p["id"] == 3)
    assert product["promotion"] is None and product["member_promotion"]["members_only"]
    quote = user.post("/api/cart/quote", json={"items": [{"product_id": 3, "quantity": 2}]}).json()
    assert quote["discount_minor"] == 0 and quote["member_savings_minor"] == 700 + 500

    # გამოწერა: პირველი გადახდა ბარათით, ბარათი ინახება
    sub = subscribe(user)
    assert sub["is_member"] and sub["auto_renew"] and sub["card_mask"]
    assert not user.post("/api/subscription").status_code == 200  # ორჯერ ვერ გამოიწერს

    quote = user.post("/api/cart/quote", json={"items": [{"product_id": 3, "quantity": 2}]}).json()
    assert quote["member"] and quote["delivery_fee_minor"] == 0 and quote["discount_minor"] == 700
    order = place(user, [{"product_id": 3, "quantity": 2}]).json()["order"]
    assert order["total_minor"] == 7000 - 700 and order["member_order"]
    assert order["items"][0]["promotion_title"].startswith("გამომწერებს:")
    assert user.get("/api/subscription").json()["subscription"]["saved_minor"] == 700 + 500

    subs = admin.get("/api/admin/subscriptions").json()["subscriptions"]
    assert subs[0]["user"]["email"] == "member@shop.ge" and subs[0]["paid_minor"] == 999
    customers = {c["email"]: c for c in admin.get("/api/admin/customers").json()["customers"]}
    assert customers["member@shop.ge"]["is_member"]


def test_declined_first_payment_is_not_membership(app):
    user = client_for(app, "declined@shop.ge")
    r = user.post("/api/subscription")
    pay_on_mock_bank(user, r.json()["payment_url"], action="decline")
    sub = user.get("/api/subscription").json()["subscription"]
    assert not sub["is_member"] and sub["status"] == "pending" and sub["can_subscribe"]
    assert user.post("/api/cart/quote", json={"items": [{"product_id": 6, "quantity": 1}]}).json()["delivery_fee_minor"] == 500


def test_monthly_renewal_charges_saved_card(app):
    user = client_for(app, "renew@shop.ge")
    sub = subscribe(user)
    first_end = datetime.fromisoformat(sub["current_period_end"])
    # ვადის დადგომამდე არაფერი ხდება
    assert renew(app) == {"renewed": 0, "failed": 0, "expired": 0}
    # ვადა დადგა: ბარათიდან ავტომატურად ჩამოიჭრება და თვე გრძელდება ძველი ბოლოდან
    assert renew(app, now=first_end + timedelta(minutes=5))["renewed"] == 1
    sub = user.get("/api/subscription").json()["subscription"]
    assert sub["is_member"] and datetime.fromisoformat(sub["current_period_end"]) == add_month(first_end)
    assert admin_client(app).get("/api/admin/subscriptions").json()["subscriptions"][0]["months"] == 2


def test_failed_renewal_then_expiry(app):
    user = client_for(app, "broke@shop.ge")
    subscribe(user)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    expire_period(app, "broke@shop.ge", now - timedelta(minutes=1))
    with db_of(app) as conn:
        rec_id = conn.execute("SELECT rec_id FROM subscriptions").fetchone()[0]
    app.state.payment_provider.decline_next_charge(rec_id)

    assert renew(app, now=now)["failed"] == 1
    sub = user.get("/api/subscription").json()["subscription"]
    assert sub["status"] == "past_due" and not sub["is_member"] and sub["last_error"]
    assert sub["can_subscribe"]
    # იმავე დღეს თავიდან არ ვცდით
    assert renew(app, now=now + timedelta(hours=2)) == {"renewed": 0, "failed": 0, "expired": 0}
    # 3 დღის შემდეგ საბოლოოდ სრულდება და ბარათი იშლება
    assert renew(app, now=now + timedelta(days=4))["expired"] == 1
    with db_of(app) as conn:
        row = conn.execute("SELECT status, rec_id FROM subscriptions").fetchone()
    assert row["status"] == "expired" and row["rec_id"] is None


def test_cancel_keeps_benefits_until_period_end(app):
    user = client_for(app, "cancel@shop.ge")
    sub = subscribe(user)
    r = user.post("/api/subscription/cancel")
    assert r.status_code == 200
    sub = r.json()["subscription"]
    assert sub["is_member"] and not sub["auto_renew"] and sub["can_resume"]
    assert user.post("/api/subscription/resume").json()["subscription"]["auto_renew"]
    user.post("/api/subscription/cancel")

    end = datetime.fromisoformat(sub["current_period_end"])
    assert renew(app, now=end + timedelta(minutes=1))["expired"] == 1  # ბარათიდან აღარ ჩამოიჭრება
    assert not user.get("/api/subscription").json()["subscription"]["is_member"]


def test_admin_refunds_subscription(app):
    user = client_for(app, "refundsub@shop.ge")
    subscribe(user)
    admin = admin_client(app)
    sub_id = admin.get("/api/admin/subscriptions").json()["subscriptions"][0]["id"]
    r = admin.post(f"/api/admin/subscriptions/{sub_id}/refund")
    assert r.status_code == 200 and r.json()["refunded_minor"] == 999
    assert admin.post(f"/api/admin/subscriptions/{sub_id}/refund").status_code == 409
    sub = user.get("/api/subscription").json()["subscription"]
    assert not sub["is_member"] and sub["status"] == "expired"


def test_subscription_disabled(app):
    admin = admin_client(app)
    admin.put("/api/admin/settings", json={"delivery_fee": 5, "subscription_enabled": False, "subscription_price": 9.99})
    user = client_for(app, "off@shop.ge")
    assert user.post("/api/subscription").status_code == 409
    quote = user.post("/api/cart/quote", json={"items": [{"product_id": 6, "quantity": 1}]}).json()
    assert quote["member_savings_minor"] == 0


def test_add_month_clamps_day():
    assert add_month(datetime(2027, 1, 31, tzinfo=timezone.utc)).day == 28
    assert add_month(datetime(2026, 12, 15, tzinfo=timezone.utc)) == datetime(2027, 1, 15, tzinfo=timezone.utc)
