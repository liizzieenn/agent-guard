from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.deps import Settings

GOOD = {"number": "4111 1111 1111 1111", "expiry": "12/30", "cvc": "123", "holder": "TEST"}
DECLINED = {"number": "4000 0000 0000 0002", "expiry": "12/30", "cvc": "123"}


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(db_path=str(tmp_path / "t.sqlite3"), admin_identifier="admin@chqara.ge"))


def client(app, ident="nino@mail.ge", name="ნინო") -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"name": name, "identifier": ident, "password": "password123"})
    assert r.status_code == 200, r.text
    return c


def food_body(c, **kw):
    v = c.get("/api/venues", params={"kind": "restaurant", "q": "ხინკალი"}).json()["venues"][0]
    menu = c.get(f"/api/venues/{v['id']}").json()["menu"]
    body = {"venue_id": v["id"], "items": [{"item_id": menu[0]["id"], "quantity": 10},
                                           {"item_id": menu[5]["id"], "quantity": 1}],
            "district": "საბურთალო", "contact": {"name": "ნინო", "phone": "+995 555 12 34 56"},
            "address": {"city": "თბილისი", "street": "ვაჟა-ფშაველას გამზირი", "house_number": "12ა",
                        "details": "მე-2 სადარბაზო, მე-5 სართული, ბ. 17", "door_code": "1234#",
                        "lat": 41.7251, "lng": 44.7457},
            "payment_method": "card", "card": GOOD}
    return body | kw


def age(app, table, oid, seconds):
    with app.state.db.connect() as c:
        old = (datetime.now(UTC) - timedelta(seconds=seconds)).isoformat(timespec="seconds")
        c.execute(f"UPDATE {table} SET status_at = ? WHERE id = ?", (old, oid))


def test_auth_flow(app):
    c = client(app)
    assert c.get("/api/auth/me").json()["user"]["name"] == "ნინო"
    assert TestClient(app).post("/api/auth/register", json={
        "name": "x", "identifier": "nino@mail.ge", "password": "password123"}).status_code in (409, 422)
    assert TestClient(app).post("/api/auth/login", json={
        "identifier": "nino@mail.ge", "password": "wrong-pass"}).status_code == 401
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").status_code == 401


def test_venues_search_and_eta(app):
    c = TestClient(app)
    all_ = c.get("/api/venues").json()["venues"]
    assert len(all_) == 9 and {v["kind"] for v in all_} >= {"restaurant", "grocery", "pharmacy"}
    near = c.get("/api/venues", params={"q": "ხინკალი", "district": "ვაკე"}).json()["venues"][0]
    far = c.get("/api/venues", params={"q": "ხინკალი", "district": "გლდანი"}).json()["venues"][0]
    assert far["eta_minutes"] > near["eta_minutes"] and near["delivery_percent"] == 15
    assert c.get("/api/venues", params={"district": "მარსი"}).status_code == 422


def test_food_order_card_and_status_progress(app):
    c = client(app)
    r = c.post("/api/food/orders", json=food_body(c))
    assert r.status_code == 201, r.text
    o = r.json()["order"]
    assert o["status"] == "accepted" and o["payment_status"] == "paid" and o["card_last4"] == "1111"
    sub = 10 * 120 + 350
    assert o["delivery_fee_minor"] == round(sub * 0.15) and o["total_minor"] == sub + o["delivery_fee_minor"]
    assert o["address"]["house_number"] == "12ა" and o["address"]["door_code"] == "1234#"
    assert o["contact"]["name"] == "ნინო"
    age(app, "food_orders", o["id"], 45)
    o = c.get(f"/api/food/orders/{o['id']}").json()["order"]
    assert o["status"] == "on_the_way" and not o["can_cancel"]
    assert c.post(f"/api/food/orders/{o['id']}/cancel").status_code == 409


def test_food_declined_card_min_order_and_cancel(app):
    c = client(app)
    r = c.post("/api/food/orders", json=food_body(c, card=DECLINED))
    assert r.status_code == 402 and r.json()["detail"]["code"] == "CARD_DECLINED"
    small = food_body(c)
    small["items"] = small["items"][1:]
    assert c.post("/api/food/orders", json=small).status_code == 409
    o = c.post("/api/food/orders", json=food_body(c, payment_method="cash", card=None)).json()["order"]
    assert o["payment_status"] == "cash_on_delivery"
    o = c.post(f"/api/food/orders/{o['id']}/cancel").json()["order"]
    assert o["status"] == "cancelled" and o["payment_status"] == "not_required"


def test_orders_are_private(app):
    a, b = client(app), client(app, "+995555000111", "გიო")
    o = a.post("/api/food/orders", json=food_body(a)).json()["order"]
    assert b.get(f"/api/food/orders/{o['id']}").status_code == 404
    assert b.get("/api/my/orders").json()["orders"] == []
    assert b.get("/api/admin/orders").status_code == 403


def test_taxi_quote_ride_driver_and_cancel_fee(app):
    c = client(app)
    q = c.post("/api/taxi/quote", json={"from_district": "ვაკე", "to_district": "გლდანი"}).json()
    fares = {o["ride_class"]: o["fare_minor"] for o in q["options"]}
    assert fares["economy"] < fares["comfort"] < fares["xl"]
    body = {"from_district": "ვაკე", "from_street": "ჭავჭავაძის 1", "to_district": "გლდანი",
            "to_street": "ხიზანიშვილის 5", "ride_class": "comfort", "payment_method": "card", "card": GOOD,
            "from_lat": 41.709, "from_lng": 44.757, "note": "მე-2 სადარბაზოსთან"}
    ride = c.post("/api/taxi/rides", json=body).json()["ride"]
    assert ride["status"] == "searching" and ride["driver"] is None and ride["total_minor"] == fares["comfort"]
    assert ride["note"] == "მე-2 სადარბაზოსთან"
    age(app, "rides", ride["id"], 45)
    ride = c.get(f"/api/taxi/rides/{ride['id']}").json()["ride"]
    assert ride["status"] == "arriving" and ride["driver"]["car"] in ("Toyota Camry", "Mercedes E-Class")
    r = c.post(f"/api/taxi/rides/{ride['id']}/cancel").json()
    assert r["cancel_fee_minor"] == 200 and r["ride"]["payment_status"] == "partially_refunded"


def test_admin_sets_status(app):
    c, admin = client(app), client(app, "admin@chqara.ge", "ადმინი")
    o = c.post("/api/food/orders", json=food_body(c)).json()["order"]
    assert admin.post(f"/api/admin/food/{o['id']}/status", json={"status": "delivered"}).json()["ok"]
    assert c.get(f"/api/food/orders/{o['id']}").json()["order"]["status"] == "delivered"
    assert len(admin.get("/api/admin/orders").json()["orders"]) == 1
    v = o["venue"]
    vid = c.get("/api/venues", params={"q": v["name"]}).json()["venues"][0]["id"]
    admin.post(f"/api/admin/venues/{vid}", json={"is_open": False})
    assert c.post("/api/food/orders", json=food_body(c)).status_code == 409


def test_pages_served(app):
    c = TestClient(app)
    assert "ჩქარა" in c.get("/").text and c.get("/admin").status_code == 200


def test_quote_fee_is_15_percent_everywhere(app):
    c = TestClient(app)
    for v in c.get("/api/venues").json()["venues"]:
        item = c.get(f"/api/venues/{v['id']}").json()["menu"][0]
        q = c.post("/api/food/quote", json={"venue_id": v["id"], "district": "გლდანი",
                                            "items": [{"item_id": item["id"], "quantity": 3}]}).json()
        assert q["delivery_fee_minor"] == round(q["subtotal_minor"] * 0.15)
        assert q["total_minor"] == q["subtotal_minor"] + q["delivery_fee_minor"]


def test_address_fields_required(app):
    c = client(app)
    body = food_body(c)
    body["address"]["house_number"] = ""
    assert c.post("/api/food/orders", json=body).status_code == 422


def test_old_database_is_migrated(tmp_path):
    import sqlite3
    path = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE food_orders (id INTEGER PRIMARY KEY, number TEXT, user_id INTEGER, venue_id INTEGER, "
                 "district TEXT, street TEXT, phone TEXT, note TEXT, subtotal_minor INTEGER, "
                 "delivery_fee_minor INTEGER, total_minor INTEGER, payment_method TEXT, payment_status TEXT, "
                 "card_last4 TEXT, status TEXT, status_at TEXT, auto INTEGER, eta_minutes INTEGER, created_at TEXT)")
    conn.commit()
    conn.close()
    create_app(Settings(db_path=str(path)))
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(food_orders)")}
    assert {"customer_name", "house_number", "door_code", "lat"} <= cols
    ride_cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(rides)")}
    assert {"from_lat", "to_lng", "note"} <= ride_cols


def test_cafe_sells_coffee(app):
    c = TestClient(app)
    cafe = c.get("/api/venues", params={"kind": "cafe"}).json()["venues"]
    assert [v["name"] for v in cafe] == ["დილის ფინჯანი"]
    assert c.get("/api/venues", params={"q": "კაპუჩინო"}).json()["venues"][0]["kind"] == "cafe"
    menu = c.get(f"/api/venues/{cafe[0]['id']}").json()["menu"]
    assert {"ესპრესო", "ლატე", "ამერიკანო"} <= {m["name"] for m in menu}


def test_new_venue_added_to_existing_db(tmp_path):
    path = str(tmp_path / "x.sqlite3")
    app = create_app(Settings(db_path=path))
    with app.state.db.connect() as c:
        c.execute("DELETE FROM menu_items WHERE venue_id IN (SELECT id FROM venues WHERE kind = 'cafe')")
        c.execute("DELETE FROM venues WHERE kind = 'cafe'")
    app = create_app(Settings(db_path=path))
    c = TestClient(app)
    assert len(c.get("/api/venues", params={"kind": "cafe"}).json()["venues"]) == 1
    with app.state.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM drivers").fetchone()[0] == 6
