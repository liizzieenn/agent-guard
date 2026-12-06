"""მაღაზიის API-ის ტესტები: რეგისტრაცია, აქციები, შეკვეთები, ბარათით გადახდა (mock), თანხის დაბრუნება, ადმინი."""
from __future__ import annotations

import dataclasses
import re

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.config import load_settings

ADMIN = {"identifier": "admin@shop.ge", "password": "admin-pass-123"}
ADDRESS = {"city": "თბილისი", "street": "ჭავჭავაძის გამზირი", "house_number": "12ა",
           "details": "მე-3 სადარბაზო", "door_code": "1234#", "lat": 41.71, "lng": 44.75}


@pytest.fixture()
def app(tmp_path):
    settings = dataclasses.replace(
        load_settings(), database_path=tmp_path / "store.sqlite3", uploads_dir=tmp_path / "uploads",
        public_url="http://testserver", admin_email=ADMIN["identifier"], admin_password=ADMIN["password"],
        payment_mode="mock")
    return create_app(settings)


def client_for(app, identifier=None, password="secret-pass-1", name="ნინო ბერიძე"):
    client = TestClient(app)
    if identifier:
        r = client.post("/api/auth/register", json={"name": name, "identifier": identifier, "password": password})
        assert r.status_code == 200, r.text
    return client


def admin_client(app):
    client = TestClient(app)
    assert client.post("/api/auth/login", json=ADMIN).status_code == 200
    return client


def product_id(client, name):
    return next(p["id"] for p in client.get("/api/products").json()["products"] if p["name"] == name)


def place(client, items, method="cash"):
    return client.post("/api/orders", json={
        "items": items, "payment_method": method, "address": ADDRESS,
        "contact": {"name": "ნინო ბერიძე", "phone": "555 12 34 56"}})


# ---------- რეგისტრაცია ----------

def test_register_with_email_and_phone(app):
    by_email = client_for(app, "Nino@Example.com")
    assert by_email.get("/api/auth/me").json()["user"]["email"] == "nino@example.com"
    by_phone = client_for(app, "0555 12 34 56")
    assert by_phone.get("/api/auth/me").json()["user"]["phone"] == "+995555123456"


def test_duplicate_and_wrong_password(app):
    client_for(app, "555123456")
    again = TestClient(app).post("/api/auth/register",
                                 json={"name": "სხვა", "identifier": "+995 555 12 34 56", "password": "another-pass"})
    assert again.status_code == 409
    wrong = TestClient(app).post("/api/auth/login", json={"identifier": "555123456", "password": "nope-nope"})
    assert wrong.status_code == 401
    ok = TestClient(app).post("/api/auth/login", json={"identifier": "555 12 34 56", "password": "secret-pass-1"})
    assert ok.status_code == 200


def test_invalid_identifier_and_weak_password(app):
    c = TestClient(app)
    assert c.post("/api/auth/register", json={"name": "ა ბ", "identifier": "12345", "password": "secret-pass-1"}).status_code == 422
    assert c.post("/api/auth/register", json={"name": "ა ბ", "identifier": "a@b.ge", "password": "short"}).status_code == 422


def test_login_throttle(app):
    client_for(app, "x@y.ge")
    c = TestClient(app)
    for _ in range(8):
        c.post("/api/auth/login", json={"identifier": "x@y.ge", "password": "wrong-pass"})
    assert c.post("/api/auth/login", json={"identifier": "x@y.ge", "password": "secret-pass-1"}).status_code == 429


def test_order_requires_login(app):
    c = TestClient(app)
    assert place(c, [{"product_id": 1, "quantity": 1}]).status_code == 401


# ---------- აქციები ----------

def test_bundle_and_percent_promotions(app):
    admin = admin_client(app)
    hoodie = product_id(admin, "ჰაკათონის ჰუდი")
    r = admin.post("/api/admin/promotions", json={"title": "2+1 ჰუდებზე", "kind": "bundle",
                                                  "buy_quantity": 2, "free_quantity": 1, "product_id": hoodie})
    assert r.status_code == 201, r.text
    r = admin.post("/api/admin/promotions", json={"title": "საკანცელარიო -20%", "kind": "percent",
                                                  "percent": 20, "category": "საკანცელარიო"})
    assert r.status_code == 201

    c = TestClient(app)
    notebook = product_id(c, "ბლოკნოტი")
    quote = c.post("/api/cart/quote", json={"items": [{"product_id": hoodie, "quantity": 3},
                                                      {"product_id": notebook, "quantity": 2}]}).json()
    lines = {l["name"]: l for l in quote["lines"]}
    assert lines["ჰაკათონის ჰუდი"]["discount_minor"] == 8500          # 3 ჰუდი, მესამე უფასოა
    assert lines["ბლოკნოტი"]["discount_minor"] == 600                 # 2 × 15 ₾ × 20%
    assert quote["delivery_fee_minor"] == 500                          # მიტანა 5 ₾ (არაგამომწერი)
    assert quote["total_minor"] == 3 * 8500 + 2 * 1500 - 8500 - 600 + 500

    products = {p["name"]: p for p in c.get("/api/products").json()["products"]}
    assert products["ჰაკათონის ჰუდი"]["promotion"]["label"] == "2+1"
    assert products["ბლოკნოტი"]["promotion"]["unit_price_minor"] == 1200


def test_expired_promotion_is_ignored(app):
    admin = admin_client(app)
    admin.post("/api/admin/promotions", json={"title": "ძველი", "kind": "percent", "percent": 50,
                                              "starts_at": "2020-01-01T00:00:00Z", "ends_at": "2020-02-01T00:00:00Z"})
    quote = TestClient(app).post("/api/cart/quote", json={"items": [{"product_id": 1, "quantity": 1}]}).json()
    assert quote["discount_minor"] == 0


def test_promotion_validation(app):
    admin = admin_client(app)
    r = admin.post("/api/admin/promotions", json={"title": "ცარიელი", "kind": "bundle"})
    assert r.status_code == 422 and "2+1" in r.json()["detail"]


# ---------- ნაღდი ფული კურიერთან + თანხის დაბრუნება ----------

def test_cash_order_delivery_and_partial_refund(app):
    user = client_for(app, "buyer@shop.ge")
    pen = product_id(user, "კალამი")
    r = place(user, [{"product_id": pen, "quantity": 4}])
    assert r.status_code == 201, r.text
    order = r.json()["order"]
    assert (order["status"], order["payment_status"], order["total_minor"]) == ("new", "unpaid", 1200 + 500)
    assert order["delivery_fee_minor"] == 500
    assert order["address"]["door_code"] == "1234#" and order["customer"]["phone"] == "+995555123456"
    assert not order["can_request_refund"]

    admin = admin_client(app)
    listed = admin.get("/api/admin/orders").json()["orders"][0]
    assert listed["account"]["email"] == "buyer@shop.ge"
    delivered = admin.patch(f"/api/admin/orders/{order['id']}", json={"status": "delivered"}).json()["order"]
    assert delivered["payment_status"] == "paid" and delivered["delivered_at"]

    order = user.get(f"/api/orders/{order['id']}").json()["order"]
    assert order["can_request_refund"] and not order["can_cancel"]
    item_id = order["items"][0]["id"]
    r = user.post(f"/api/orders/{order['id']}/refund-requests",
                  json={"reason": "ერთი კალამი არ წერს", "items": [{"item_id": item_id, "quantity": 1}]})
    assert r.status_code == 201, r.text
    # მეორე მოთხოვნა, სანამ პირველი განიხილება, არ შეიძლება
    assert user.post(f"/api/orders/{order['id']}/refund-requests",
                     json={"reason": "კიდევ ერთი", "items": [{"item_id": item_id, "quantity": 1}]}).status_code == 409

    refund = admin.get("/api/admin/refunds").json()["refunds"][0]
    assert refund["amount_minor"] == 300 and refund["status"] == "requested"
    assert admin.post(f"/api/admin/refunds/{refund['id']}/approve", json={"note": "კურიერმა დააბრუნა"}).status_code == 200
    order = user.get(f"/api/orders/{order['id']}").json()["order"]
    assert order["refunded_minor"] == 300 and order["payment_status"] == "partially_refunded"
    assert order["items"][0]["refunded_quantity"] == 1


def test_refund_cannot_exceed_quantity(app):
    user = client_for(app, "q@shop.ge")
    order = place(user, [{"product_id": 1, "quantity": 1}]).json()["order"]
    admin_client(app).patch(f"/api/admin/orders/{order['id']}", json={"status": "delivered"})
    r = user.post(f"/api/orders/{order['id']}/refund-requests",
                  json={"reason": "მეტი მინდა", "items": [{"item_id": order["items"][0]["id"], "quantity": 2}]})
    assert r.status_code == 400


def test_reject_refund_requires_note(app):
    user = client_for(app, "r@shop.ge")
    order = place(user, [{"product_id": 3, "quantity": 1}]).json()["order"]
    admin = admin_client(app)
    admin.patch(f"/api/admin/orders/{order['id']}", json={"status": "delivered"})
    user.post(f"/api/orders/{order['id']}/refund-requests",
              json={"reason": "არ მომეწონა", "items": [{"item_id": order["items"][0]["id"], "quantity": 1}]})
    refund_id = admin.get("/api/admin/refunds").json()["refunds"][0]["id"]
    assert admin.post(f"/api/admin/refunds/{refund_id}/reject", json={"note": ""}).status_code == 422
    assert admin.post(f"/api/admin/refunds/{refund_id}/reject", json={"note": "ნივთი დაზიანებულია"}).status_code == 200


# ---------- ბარათით გადახდა (mock ბანკი) ----------

def pay_on_mock_bank(client, payment_url, action="approve"):
    path = re.sub(r"^https?://[^/]+", "", payment_url)
    assert client.get(path).status_code == 200
    card = TEST_CARD if action == "approve" else {}
    return client.post(path, data={"action": action, **card}, follow_redirects=False)


TEST_CARD = {"card_number": "4111 1111 1111 1111", "card_expiry": "12/39", "card_cvc": "123"}


def test_mock_bank_requires_valid_card(app):
    user = client_for(app, "cardcheck@shop.ge")
    body = place(user, [{"product_id": 2, "quantity": 1}], method="card").json()
    path = re.sub(r"^https?://[^/]+", "", body["payment_url"])
    for bad in ({}, {**TEST_CARD, "card_number": "4111 1111 1111 1112"}, {**TEST_CARD, "card_expiry": "01/20"},
                {**TEST_CARD, "card_cvc": "1"}):
        r = user.post(path, data={"action": "approve", **bad}, follow_redirects=False)
        assert r.status_code == 400 and "class=\"err\"" in r.text
    assert user.get(f"/api/orders/{body['order']['id']}").json()["order"]["payment_status"] == "pending"
    r = user.post(path, data={"action": "approve", **TEST_CARD, "card_number": "4000000000000002"},
                  follow_redirects=False)
    assert r.status_code == 303
    assert user.get(f"/api/orders/{body['order']['id']}").json()["order"]["payment_status"] == "failed"


def test_card_payment_success_and_cancel_refunds(app):
    user = client_for(app, "card@shop.ge")
    body = place(user, [{"product_id": 2, "quantity": 1}], method="card").json()
    order, url = body["order"], body["payment_url"]
    assert order["status"] == "awaiting_payment" and url

    redirect = pay_on_mock_bank(user, url)
    assert redirect.status_code == 303 and f"payment-result.html?order={order['id']}" in redirect.headers["location"]
    order = user.get(f"/api/orders/{order['id']}").json()["order"]
    assert (order["status"], order["payment_status"]) == ("new", "paid")

    # კურიერი ჯერ არ გამოსულა: მომხმარებელი აუქმებს და ფული ავტომატურად ბრუნდება ბარათზე
    order = user.post(f"/api/orders/{order['id']}/cancel").json()["order"]
    assert order["status"] == "cancelled" and order["payment_status"] == "refunded"
    assert order["refunded_minor"] == order["total_minor"]


def test_card_payment_declined_then_retry(app):
    user = client_for(app, "decline@shop.ge")
    body = place(user, [{"product_id": 4, "quantity": 1}], method="card").json()
    pay_on_mock_bank(user, body["payment_url"], action="decline")
    order = user.get(f"/api/orders/{body['order']['id']}").json()["order"]
    assert (order["status"], order["payment_status"], order["can_pay"]) == ("awaiting_payment", "failed", True)

    retry = user.post(f"/api/orders/{order['id']}/pay").json()
    pay_on_mock_bank(user, retry["payment_url"])
    order = user.get(f"/api/orders/{order['id']}").json()["order"]
    assert order["payment_status"] == "paid"


def test_card_refund_after_delivery(app):
    user = client_for(app, "cardref@shop.ge")
    body = place(user, [{"product_id": 5, "quantity": 2}], method="card").json()
    pay_on_mock_bank(user, body["payment_url"])
    admin = admin_client(app)
    oid = body["order"]["id"]
    assert admin.patch(f"/api/admin/orders/{oid}", json={"status": "delivered"}).status_code == 200
    item_id = body["order"]["items"][0]["id"]
    user.post(f"/api/orders/{oid}/refund-requests", json={"reason": "ორივე დაზიანებულია",
                                                         "items": [{"item_id": item_id, "quantity": 2}]})
    refund_id = admin.get("/api/admin/refunds").json()["refunds"][0]["id"]
    assert admin.post(f"/api/admin/refunds/{refund_id}/approve", json={}).status_code == 200
    order = user.get(f"/api/orders/{oid}").json()["order"]
    # ჩაბარების შემდეგ ბრუნდება პროდუქტების ფასი; მიტანის 5 ₾ არა (მომსახურება შესრულდა)
    assert order["refunded_minor"] == 2 * 1500 and order["payment_status"] == "partially_refunded"
    assert admin.get("/api/admin/orders").json()["orders"][0]["payments"][0]["status"] == "PartialReturned"


def test_admin_cannot_progress_unpaid_card_order(app):
    user = client_for(app, "unpaid@shop.ge")
    body = place(user, [{"product_id": 6, "quantity": 1}], method="card").json()
    r = admin_client(app).patch(f"/api/admin/orders/{body['order']['id']}", json={"status": "delivering"})
    assert r.status_code == 409


def test_bank_callback_is_verified_against_bank(app):
    user = client_for(app, "cb@shop.ge")
    body = place(user, [{"product_id": 6, "quantity": 1}], method="card").json()
    pay_id = body["payment_url"].rsplit("/", 1)[-1]
    # ყალბი callback: ბანკში გადახდა ჯერ Created-ია, ამიტომ შეკვეთა გადახდილი არ ხდება
    assert TestClient(app).post("/api/payments/tbc/callback", json={"PaymentId": pay_id}).status_code == 200
    order = user.get(f"/api/orders/{body['order']['id']}").json()["order"]
    assert order["payment_status"] == "pending"


# ---------- უსაფრთხოება ----------

def test_users_cannot_see_each_others_orders(app):
    owner = client_for(app, "owner@shop.ge")
    order = place(owner, [{"product_id": 1, "quantity": 1}]).json()["order"]
    stranger = client_for(app, "stranger@shop.ge")
    assert stranger.get(f"/api/orders/{order['id']}").status_code == 404
    assert stranger.post(f"/api/orders/{order['id']}/cancel").status_code == 404
    assert stranger.get("/api/orders").json()["orders"] == []


def test_admin_endpoints_require_admin(app):
    user = client_for(app, "plain@shop.ge")
    assert user.get("/api/admin/orders").status_code == 403
    assert TestClient(app).get("/api/admin/orders").status_code == 401


def test_cross_origin_write_rejected(app):
    user = client_for(app, "csrf@shop.ge")
    r = user.post("/api/orders/1/cancel", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_inactive_product_cannot_be_ordered(app):
    admin = admin_client(app)
    product = admin.get("/api/admin/products").json()["products"][-1]
    r = admin.patch(f"/api/admin/products/{product['id']}",
                    data={"name": product["name"], "category": product["category"], "price": "20",
                          "description": "", "is_active": "false"})
    assert r.status_code == 200, r.text
    user = client_for(app, "inactive@shop.ge")
    assert place(user, [{"product_id": product["id"], "quantity": 1}]).status_code == 422


def test_private_files_are_not_served(app):
    c = TestClient(app)
    assert c.get("/server/app.py").status_code == 404
    assert c.get("/data/store.sqlite3").status_code == 404
    assert c.get("/.env").status_code == 404
    assert c.get("/").status_code == 200


# ---------- პროდუქტის დამატება ფოტოებით ----------

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_admin_creates_product_with_images(app):
    admin = admin_client(app)
    r = admin.post("/api/admin/products",
                   data={"name": "ქუდი", "category": "ტანსაცმელი", "price": "29.90", "description": "თბილი ქუდი"},
                   files=[("images", ("a.png", PNG, "image/png")), ("images", ("b.png", PNG, "image/png"))])
    assert r.status_code == 201, r.text
    product = r.json()["product"]
    assert product["price_minor"] == 2990 and len(product["images"]) == 2
    assert admin.get("/" + product["images"][0]).status_code == 200

    bad = admin.post("/api/admin/products", data={"name": "ცუდი", "category": "x y", "price": "5"},
                     files=[("images", ("evil.png", b"<script>alert(1)</script>", "image/png"))])
    assert bad.status_code == 415

    r = admin.patch(f"/api/admin/products/{product['id']}",
                    data={"name": "ქუდი", "category": "ტანსაცმელი", "price": "25", "description": "",
                          "remove_images": product["images"][0]})
    assert r.json()["product"]["images"] == product["images"][1:]
    assert admin.delete(f"/api/admin/products/{product['id']}").status_code == 200


def test_customers_list(app):
    user = client_for(app, "list@shop.ge", name="ლუკა")
    place(user, [{"product_id": 6, "quantity": 2}])
    customers = admin_client(app).get("/api/admin/customers").json()["customers"]
    luka = next(c for c in customers if c["name"] == "ლუკა")
    assert luka["orders_count"] == 1


# ---------- მარაგი ----------

def test_seed_thermos_spelling(app):
    names = [p["name"] for p in TestClient(app).get("/api/products").json()["products"]]
    assert "თერმოსი" in names and "ტერმოსი" not in names


def test_stock_decrements_blocks_and_restores(app):
    admin = admin_client(app)
    pid = product_id(admin, "კალამი")
    product = next(p for p in admin.get("/api/admin/products").json()["products"] if p["id"] == pid)
    assert product["stock"] is None  # ნაგულისხმევად არ აღირიცხება
    r = admin.patch(f"/api/admin/products/{pid}", data={
        "name": product["name"], "category": product["category"], "price": "3", "is_active": "true", "stock": "2"})
    assert r.status_code == 200, r.text

    buyer = client_for(app, "stock@example.com")
    assert place(buyer, [{"product_id": pid, "quantity": 3}]).status_code == 422  # მეტი, ვიდრე მარაგშია
    order = place(buyer, [{"product_id": pid, "quantity": 2}])
    assert order.status_code == 201, order.text
    stock = lambda: next(p for p in buyer.get("/api/products").json()["products"] if p["id"] == pid)["stock"]
    assert stock() == 0
    assert place(buyer, [{"product_id": pid, "quantity": 1}]).status_code == 422

    order_id = order.json()["order"]["id"]
    assert admin.patch(f"/api/admin/orders/{order_id}", json={"status": "cancelled"}).status_code == 200
    assert stock() == 2

    bad = admin.patch(f"/api/admin/products/{pid}", data={
        "name": product["name"], "category": product["category"], "price": "3", "stock": "-1"})
    assert bad.status_code == 422
