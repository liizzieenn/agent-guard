"""A storefront can request a single bounded Devnet transfer, not choose the recipient."""
from dataclasses import replace

import pytest

from common.merchants import payment_methods, solana_store_demo_enabled
from payment_adapter.store_checkout import CheckoutError, StoreOrder
from payment_adapter.store_devnet import checked_terms


@pytest.fixture
def demo(monkeypatch):
    wallet = "4Rzx78NeUNiGyjFz9MpZn2BjXUnJauR1zrwKwBhKXz2W"
    monkeypatch.setenv("STORE_SOLANA_CHECKOUT", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://localhost:8800")
    monkeypatch.setenv("TBC_MODE", "mock")
    monkeypatch.setenv("SOLANA_WALLET_STORE_MAIN", wallet)
    monkeypatch.setenv("SOLANA_LAMPORTS_PER_GEL", "100000")
    order = StoreOrder(order_id=3, number="1003", total_minor=800, payment_status="pending", payment_url=None,
                       solana={"wallet": wallet, "network": "devnet", "lamports": 800000, "memo": "yvelaferi:order:1003"})
    return order, wallet


def test_demo_accepts_only_matching_terms(demo):
    order, wallet = demo
    assert checked_terms(order, 800) == (wallet, 800000, "yvelaferi:order:1003")
    assert "solana_devnet" in payment_methods("store_main")
    assert "solana_devnet" not in payment_methods("store_a")


@pytest.mark.parametrize(("field","bad"), [
    ("wallet", "11111111111111111111111111111111"),
    ("network", "mainnet"),
    ("lamports", 0),
    ("lamports", 900000),
    ("memo", "yvelaferi:order:1234"),
    ("signature", "already-set"),
])
def test_tampered_merchant_terms_prevent_signing(demo, field, bad):
    order, _ = demo
    with pytest.raises(CheckoutError):
        checked_terms(replace(order, solana={**order.solana, field: bad}), 800)


@pytest.mark.parametrize(("env","bad"), [
    ("MY_STORE_URL", "http://127.0.0.1:8000"),
    ("MY_STORE_URL", "https://shop.example"),
    ("TBC_MODE", "sandbox"),
    ("STORE_SOLANA_CHECKOUT", "0"),
])
def test_regular_checkout_never_exposes_devnet(demo, monkeypatch, env, bad):
    monkeypatch.setenv(env, bad)
    assert not solana_store_demo_enabled()
    assert "solana_devnet" not in payment_methods("store_main")
    with pytest.raises(CheckoutError):
        checked_terms(demo[0], 800)
