"""Solana devnet-ით გადახდა: მაღაზია ტრანზაქციას ქსელში ამოწმებს (მიმღები, თანხა, memo), ერთი ტრანზაქცია ორჯერ
ვერ გამოიყენება, გაუქმებისას მაღაზია SOL-ს თვითონ აბრუნებს. ქსელი იმიტირებულია (FakeChain)."""
from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient
from solders.keypair import Keypair

from server.app import create_app
from server.config import load_settings
from server.solana_pay import memo_for
from tests.test_store_api import ADDRESS, ADMIN, admin_client, client_for


class FakeChain:
    """devnet-ის იმიტაცია: ტრანზაქციები signature-ით."""

    def __init__(self):
        self.txs: dict[str, dict] = {}
        self.n = 0

    def pay(self, src: str, to: str, lamports: int, memo: str, err: bool = False) -> str:
        self.n += 1
        sig = f"{'5' * 60}{self.n:08d}"
        self.txs[sig] = {"err": err, "from": src, "to": to, "lamports": lamports, "memos": [memo]}
        return sig

    # StoreSolana-ს rpc ინტერფეისი
    def transaction(self, sig):
        return self.txs.get(sig)

    def send(self, payer, *, to, lamports, memo=None):
        return self.pay(str(payer.pubkey()), to, lamports, memo or "")

    def wait(self, sig, timeout=0):
        return "confirmed"

    def balance(self, address):
        return 5_000_000


@pytest.fixture()
def chain():
    return FakeChain()


@pytest.fixture()
def app(tmp_path, chain):
    from server.solana_pay import StoreSolana
    settings = dataclasses.replace(
        load_settings(), database_path=tmp_path / "store.sqlite3", uploads_dir=tmp_path / "uploads",
        public_url="http://testserver", admin_email=ADMIN["identifier"], admin_password=ADMIN["password"],
        payment_mode="mock")
    app = create_app(settings, solana=StoreSolana(tmp_path, rpc=chain))
    admin_client(app).put("/api/admin/settings", json={"delivery_fee": 5, "subscription_price": 9.99,
                                                       "solana_enabled": True})
    return app


BUYER = str(Keypair().pubkey())


def order_with_solana(client):
    r = client.post("/api/orders", json={"items": [{"product_id": 6, "quantity": 1}], "payment_method": "solana",
                                         "address": ADDRESS, "contact": {"name": "ნინო", "phone": "555 12 34 56"}})
    assert r.status_code == 201, r.text
    return r.json()["order"]


def test_solana_payment_is_verified_on_chain(app, chain):
    user = client_for(app, "sol@shop.ge")
    assert "solana" in user.get("/api/products").json()["payment_methods"]
    order = order_with_solana(user)
    sol = order["solana"]
    assert order["status"] == "awaiting_payment" and sol["network"] == "devnet"
    assert sol["lamports"] == (300 + 500) * 100_000 // 100 and sol["memo"] == memo_for(order["number"])
    wallet = admin_client(app).get("/api/admin/solana").json()
    assert wallet["address"] == sol["wallet"] and wallet["balance_lamports"] == 5_000_000

    url = f"/api/orders/{order['id']}/solana"
    bad = {
        "მიმღები": chain.pay(BUYER, str(Keypair().pubkey()), sol["lamports"], sol["memo"]),
        "ნაკლებია": chain.pay(BUYER, sol["wallet"], sol["lamports"] - 1, sol["memo"]),
        "memo": chain.pay(BUYER, sol["wallet"], sol["lamports"], "yvelaferi:order:999"),
        "უარყო": chain.pay(BUYER, sol["wallet"], sol["lamports"], sol["memo"], err=True),
        "ჯერ არ ჩანს": "4" * 64,
    }
    for word, sig in bad.items():
        r = user.post(url, json={"signature": sig})
        assert r.status_code == 422 and word in r.json()["detail"], (word, r.text)

    good = chain.pay(BUYER, sol["wallet"], sol["lamports"], sol["memo"])
    r = user.post(url, json={"signature": good})
    assert r.status_code == 200, r.text
    paid = r.json()["order"]
    assert paid["status"] == "new" and paid["payment_status"] == "paid"
    assert paid["solana"]["signature"] == good and "explorer.solana.com" in paid["solana"]["explorer_url"]
    assert user.post(url, json={"signature": good}).status_code == 409  # ორჯერ ვერ

    other = order_with_solana(user)  # იგივე ტრანზაქცია სხვა შეკვეთაზეც ვერ გამოიყენება
    assert user.post(f"/api/orders/{other['id']}/solana", json={"signature": good}).status_code == 409


def test_cancel_returns_sol_from_store_wallet(app, chain):
    user = client_for(app, "solref@shop.ge")
    order = order_with_solana(user)
    sol = order["solana"]
    user.post(f"/api/orders/{order['id']}/solana",
              json={"signature": chain.pay(BUYER, sol["wallet"], sol["lamports"], sol["memo"])})
    r = user.post(f"/api/orders/{order['id']}/cancel")
    assert r.status_code == 200 and r.json()["order"]["payment_status"] == "refunded"
    refund = list(chain.txs.values())[-1]
    assert refund["from"] == sol["wallet"] and refund["to"] == BUYER and refund["lamports"] == sol["lamports"]
    assert refund["memos"][0].startswith(f"yvelaferi:refund:{order['number']}:")


def test_solana_disabled_by_default(tmp_path):
    settings = dataclasses.replace(load_settings(), database_path=tmp_path / "s.sqlite3", uploads_dir=tmp_path / "u",
                                   public_url="http://testserver", admin_email="", admin_password="", payment_mode="mock")
    app = create_app(settings)
    user = client_for(app, "off@shop.ge")
    assert user.get("/api/products").json()["payment_methods"] == ["cash", "card"]
    r = user.post("/api/orders", json={"items": [{"product_id": 6, "quantity": 1}], "payment_method": "solana",
                                       "address": ADDRESS, "contact": {"name": "ნინო", "phone": "555 12 34 56"}})
    assert r.status_code == 409
    assert not (tmp_path / "solana").exists()  # გასაღები მხოლოდ საჭიროებისას იქმნება


def test_linked_payer_exact_amount_and_exact_memo(app, chain):
    user = client_for(app, "bound-wallet@shop.ge")
    other = str(Keypair().pubkey())
    r = user.post("/api/orders", json={"items": [{"product_id": 6, "quantity": 1}],
                  "payment_method": "solana", "expected_solana_payer": BUYER,
                  "address": ADDRESS, "contact": {"name": "ნინო", "phone": "555 12 34 56"}})
    assert r.status_code == 201, r.text
    order = r.json()["order"]
    sol = order["solana"]
    endpoint = f"/api/orders/{order['id']}/solana"
    for payer, lamports, memo in [(other, sol["lamports"], sol["memo"]),
                                  (BUYER, sol["lamports"] + 1, sol["memo"]),
                                  (BUYER, sol["lamports"], sol["memo"] + "0")]:
        tx = chain.pay(payer, sol["wallet"], lamports, memo)
        assert user.post(endpoint, json={"signature": tx}).status_code == 422
        assert user.get(f"/api/orders/{order['id']}").json()["order"]["payment_status"] == "pending"
    tx = chain.pay(BUYER, sol["wallet"], sol["lamports"], sol["memo"])
    assert user.post(endpoint, json={"signature": tx}).json()["order"]["payment_status"] == "paid"
