"""STORE_PAYMENT_MODE=flitt: ბარათს Flitt sandbox ჭრის. აქ Flitt-ის ნაცვლად ყალბი სერვერია (httpx.MockTransport);
ცოცხალ sandbox-ზე: FLITT_LIVE=1 python -m pytest tests/test_flitt.py -k live
"""
from __future__ import annotations

import dataclasses
import json
import os
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.config import load_settings
from server.payments import FLITT_TEST_SECRET, FlittProvider, flitt_signature

APPROVE, DECLINE = "4444555511116666", "4000000000000002"
ADMIN = {"identifier": "admin@shop.ge", "password": "admin-pass-123"}
ADDRESS = {"city": "თბილისი", "street": "ჭავჭავაძის გამზირი", "house_number": "12ა", "details": ""}


class FakeFlitt:
    """Flitt-ის სატესტო მერჩანტის მინიმალური იმიტაცია: ხელმოწერის შემოწმებით."""

    def __init__(self):
        self.orders: dict[str, dict] = {}
        self.cards_seen: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)["request"]
        assert body["merchant_id"] == 1549901
        assert body["signature"] == flitt_signature(FLITT_TEST_SECRET, body)
        path, oid = req.url.path, body.get("order_id")
        if path == "/api/3dsecure_step1":
            self.cards_seen.append(body["card_number"])
            ok = body["card_number"] == APPROVE
            self.orders[oid] = {"amount": body["amount"], "reversal": 0, "status": "approved" if ok else "declined"}
            res = {"order_status": self.orders[oid]["status"], "masked_card": "444455XXXXXX6666",
                   "response_code": "" if ok else 1015}
            if ok and body.get("required_rectoken") == "Y":
                res["rectoken"] = "rt-123"
            return self._ok(res)
        if path == "/api/recurring":
            assert body["rectoken"] == "rt-123"
            self.orders[oid] = {"amount": body["amount"], "reversal": 0, "status": "approved"}
            return self._ok({"order_status": "approved"})
        if path == "/api/reverse/order_id":
            o = self.orders[oid]
            o["reversal"] += body["amount"]
            return self._ok({"reverse_status": "approved"})
        if path == "/api/status/order_id":
            o = self.orders[oid]
            return self._ok({"order_status": o["status"], "actual_amount": str(o["amount"]),
                             "reversal_amount": str(o["reversal"])})
        return httpx.Response(404, json={"response": {"response_status": "failure", "error_code": 404}})

    @staticmethod
    def _ok(res: dict) -> httpx.Response:
        return httpx.Response(200, json={"response": {"response_status": "success", **res}})


def _app(tmp_path, http=None):
    settings = dataclasses.replace(
        load_settings(), database_path=tmp_path / "store.sqlite3", uploads_dir=tmp_path / "uploads",
        public_url="http://testserver", admin_email=ADMIN["identifier"], admin_password=ADMIN["password"],
        payment_mode="flitt")
    provider = FlittProvider(settings.database_path, settings.public_url, http=http)
    return create_app(settings, payment_provider=provider)


@pytest.fixture()
def fake():
    return FakeFlitt()


@pytest.fixture()
def app(tmp_path, fake):
    return _app(tmp_path, httpx.Client(transport=httpx.MockTransport(fake), base_url="https://pay.flitt.com"))


def _user(app, identifier):
    client = TestClient(app)
    r = client.post("/api/auth/register", json={"name": "ნინო ბერიძე", "identifier": identifier,
                                                "password": "secret-pass-1"})
    assert r.status_code == 200, r.text
    return client


def _card_order(client, product_id=2):
    body = client.post("/api/orders", json={
        "items": [{"product_id": product_id, "quantity": 1}], "payment_method": "card", "address": ADDRESS,
        "contact": {"name": "ნინო ბერიძე", "phone": "555 12 34 56"}}).json()
    return body["order"], re.sub(r"^https?://[^/]+", "", body["payment_url"])


def _pay(client, path, number, action="approve"):
    return client.post(path, data={"action": action, "card_number": number, "card_expiry": "12/30",
                                   "card_cvc": "123"}, follow_redirects=False)


def test_build_provider_flitt(tmp_path):
    settings = dataclasses.replace(load_settings(), database_path=tmp_path / "s.sqlite3", payment_mode="flitt")
    from server.payments import build_provider
    assert isinstance(build_provider(settings), FlittProvider)


def test_flitt_page_and_successful_payment_then_cancel_refunds(app, fake):
    user = _user(app, "flitt@shop.ge")
    order, path = _card_order(user)
    assert path.startswith("/api/payments/card/flitt-")
    page = user.get(path).text
    assert "Flitt sandbox" in page and "4444 5555 1111 6666" in page
    r = _pay(user, path, "4444 5555 1111 6666")
    assert r.status_code == 303 and fake.cards_seen == [APPROVE]
    order = user.get(f"/api/orders/{order['id']}").json()["order"]
    assert (order["status"], order["payment_status"]) == ("new", "paid")
    assert _pay(user, path, APPROVE).status_code == 303 and len(fake.cards_seen) == 1  # მეორედ არ ჭრის

    order = user.post(f"/api/orders/{order['id']}/cancel").json()["order"]
    assert order["status"] == "cancelled" and order["payment_status"] == "refunded"
    flitt_order = next(iter(fake.orders.values()))
    assert flitt_order["reversal"] == flitt_order["amount"] == order["total_minor"]


def test_flitt_declined_card_then_retry(app, fake):
    user = _user(app, "flittdecline@shop.ge")
    order, path = _card_order(user, product_id=4)
    assert _pay(user, path, DECLINE).status_code == 303
    order = user.get(f"/api/orders/{order['id']}").json()["order"]
    assert (order["payment_status"], order["can_pay"]) == ("failed", True)
    retry = re.sub(r"^https?://[^/]+", "", user.post(f"/api/orders/{order['id']}/pay").json()["payment_url"])
    _pay(user, retry, APPROVE)
    assert user.get(f"/api/orders/{order['id']}").json()["order"]["payment_status"] == "paid"


def test_flitt_decline_button_does_not_call_bank(app, fake):
    user = _user(app, "flittbtn@shop.ge")
    order, path = _card_order(user)
    assert _pay(user, path, "", action="decline").status_code == 303
    assert fake.cards_seen == []
    assert user.get(f"/api/orders/{order['id']}").json()["order"]["payment_status"] == "failed"


def test_flitt_saved_card_recurring(tmp_path, fake):
    http = httpx.Client(transport=httpx.MockTransport(fake), base_url="https://pay.flitt.com")
    p = FlittProvider(tmp_path / "s.sqlite3", "http://testserver", http=http)
    created = p.create(reference="sub-1", title="Plan", description="Plan", amount_minor=1500, return_url="r",
                       callback_url="c", save_card=True)
    p.charge_card(created["pay_id"], APPROVE, "12/30", "123", "127.0.0.1")
    status = p.get_status(created["pay_id"])
    assert status["status"] == "Succeeded" and status["rec_id"] == "rt-123" and status["card_mask"]
    renewal = p.charge_saved(rec_id="rt-123", amount_minor=1500, reference="sub-1 renewal")
    assert renewal["status"] == "Succeeded"
    p.decline_next_charge("rt-123")
    assert p.charge_saved(rec_id="rt-123", amount_minor=1500, reference="x")["status"] == "Failed"


@pytest.mark.skipif(os.environ.get("FLITT_LIVE") != "1", reason="ცოცხალი Flitt sandbox: FLITT_LIVE=1")
def test_live_flitt_card_payment_and_refund(tmp_path):
    app = _app(tmp_path)
    user = _user(app, "flittlive@shop.ge")
    order, path = _card_order(user)
    assert _pay(user, path, APPROVE).status_code == 303
    assert user.get(f"/api/orders/{order['id']}").json()["order"]["payment_status"] == "paid"
    order = user.post(f"/api/orders/{order['id']}/cancel").json()["order"]
    assert order["payment_status"] == "refunded"
    declined, path = _card_order(user)
    _pay(user, path, DECLINE)
    assert user.get(f"/api/orders/{declined['id']}").json()["order"]["payment_status"] == "failed"
