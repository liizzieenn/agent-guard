"""ინვოისი: მყიდველი ხედავს საკუთარს, ადმინი ყველას, სხვა ვერავინ; რეკვიზიტები ადმინიდან."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_store_api import admin_client, app, client_for, pay_on_mock_bank, place  # noqa: F401


def test_invoice_for_own_order_and_admin(app):
    admin = admin_client(app)
    r = admin.put("/api/admin/settings/seller", json={
        "seller_name": "შპს ყველაფერი <b>", "seller_tax_id": "404123456",
        "seller_bank": "თიბისი ბანკი", "seller_iban": "ge29 tb00 0000 0000 0000 01"})
    assert r.status_code == 200
    assert r.json()["settings"]["seller_iban"] == "GE29TB0000000000000001"

    user = client_for(app, "invoice@shop.ge")
    order = place(user, [{"product_id": 6, "quantity": 2}]).json()["order"]
    r = user.get(f"/api/orders/{order['id']}/invoice")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert f"INV-{order['number']}" in html and "404123456" in html and "GE29TB0000000000000001" in html
    assert "შპს ყველაფერი &lt;b&gt;" in html  # ტექსტი escape-დება
    assert "invoice@shop.ge" in html and "გადასახდელია" in html
    assert "5,00 ₾" in html  # მიტანა

    assert admin.get(f"/api/orders/{order['id']}/invoice").status_code == 200
    assert client_for(app, "other@shop.ge").get(f"/api/orders/{order['id']}/invoice").status_code == 404
    assert TestClient(app).get(f"/api/orders/{order['id']}/invoice").status_code == 401


def test_paid_card_invoice_and_seller_validation(app):
    user = client_for(app, "paid@shop.ge")
    body = place(user, [{"product_id": 2, "quantity": 1}], method="card").json()
    pay_on_mock_bank(user, body["payment_url"])
    html = user.get(f"/api/orders/{body['order']['id']}/invoice").text
    assert "გადახდილია" in html and "ბარათით ონლაინ" in html

    admin = admin_client(app)
    assert admin.put("/api/admin/settings/seller", json={"seller_name": "  "}).status_code == 422
    assert user.put("/api/admin/settings/seller", json={"seller_name": "x"}).status_code == 403
