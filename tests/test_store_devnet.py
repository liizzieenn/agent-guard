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
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("STORE_SOLANA_PRIMARY", "1")
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    monkeypatch.setenv("TBC_MODE", "mock")
    monkeypatch.setenv("SOLANA_WALLET_STORE_MAIN", wallet)
    monkeypatch.setenv("SOLANA_LAMPORTS_PER_GEL", "100000")
    order = StoreOrder(order_id=3, number="1003", total_minor=800, payment_status="pending", payment_url=None,
                       solana={"wallet": wallet, "network": "devnet", "lamports": 800000, "memo": "yvelaferi:order:1003"})
    return order, wallet


@pytest.mark.parametrize("value", ["", "mock"])
def test_empty_payment_mode_counts_as_mock(demo, monkeypatch, value):
    """.env.example ships PAYMENT_MODE= (empty); that must not switch the Devnet checkout off."""
    monkeypatch.setenv("PAYMENT_MODE", value)
    assert solana_store_demo_enabled()
    assert "solana_devnet" in payment_methods("store_main")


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
    ("STORE_SOLANA_PRIMARY", "0"),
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


@pytest.mark.parametrize(("balance", "can_pay"), [(805000, True), (804999, False), (800000, False)])
def test_balance_must_cover_amount_and_fee(demo, monkeypatch, balance, can_pay):
    from solders.hash import Hash
    from solders.keypair import Keypair

    from payment_adapter import store_devnet

    class Rpc:
        def ensure_devnet(self):
            pass

        def balance(self, address):
            assert address == str(payer.pubkey())
            return balance

        def blockhash(self):
            return str(Hash.default())

        def call(self, method, *params):
            assert method == "getFeeForMessage", "unit tests never submit transactions"
            assert params[0] and params[1] == {"commitment": "confirmed"}
            return {"value": 5000}

    payer = Keypair()
    monkeypatch.setattr(store_devnet, "SolanaRpc", Rpc)
    monkeypatch.setattr(store_devnet, "load_keypair", lambda role: payer)
    terms = checked_terms(demo[0], 800)
    if can_pay:
        _, signature, raw = store_devnet.sign_devnet(*terms)
        assert signature and raw
    else:
        with pytest.raises(CheckoutError) as exc:
            store_devnet.sign_devnet(*terms)
        assert exc.value.code == "DEVNET_INSUFFICIENT_FUNDS"
        assert "0.000805 SOL" in exc.value.message_ka


def test_devnet_catalog_uses_requested_item_not_pen():
    from agent.solana_demo_planner import checkout_quantity, fallback_query, refers_to_selection

    assert fallback_query("მიყიდე 3 ცალი თერმოსი") == "თერმოსი"
    assert fallback_query("მაჩვენე ბლოკნოტი") == "ბლოკნოტი"
    assert fallback_query("სოლანათი მიყიდე 3 ცალი თერმოსი") == "თერმოსი"
    assert fallback_query("მიყიდე თერმოსი Solana Devnet-ით") == "თერმოსი"
    assert refers_to_selection("ეს მიყიდე სოლანათი")
    assert fallback_query("მიყიდე 3 ცალი იგივე") is None
    assert checkout_quantity("მიყიდე 3 ცალი იგივე") == 3
    assert refers_to_selection("მიყიდე 3 ცალი იგივე")
    assert not refers_to_selection("მიყიდე 3 ცალი სხვა პროდუქტი")
    assert checkout_quantity("არ იყიდე") is None


def test_devnet_explicit_quote_consent(demo, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from agent.clients import ToolError
    from agent.loop import Session, ShoppingAgent

    monkeypatch.setenv("SOLANA_DEMO_PAYER_WALLET", demo[1])
    sku, cid, qid = "NOT-PEN-SKU", "signed-cart", "exact-quote"
    total = {"currency": "GEL", "amount_minor": 9500}
    intent = {"id": "active", "state": {"status": "active"},
              "constraints": {"payment_method": "solana_devnet", "max_total": total}}
    guard = SimpleNamespace(revoke=Mock(), pay=Mock(side_effect=AssertionError("never send")))
    agent = ShoppingAgent(guard, SimpleNamespace(ids=("store_main",)), llm=Mock(), checkout_forms=True)
    s = Session(intent=intent, products={("store_main", sku): {"title_ka": "თერმოსი"}},
                carts={cid: {"intent_id": "active", "total": total, "quote": {"quote_id": qid}}})
    quote = {"quote_id": qid, "total": total, "shipping": {"amount": {"currency": "GEL", "amount_minor": 500}}}
    create_quote = AsyncMock(return_value=quote)
    monkeypatch.setattr(agent, "_create_quote", create_quote)
    monkeypatch.setattr(agent, "_request_cart", Mock(return_value={"status": "signed", "cart_id": cid}))
    assert "95 ₾" in asyncio.run(agent._prepare_devnet_quote(s, {"product_sku": sku, "requested_quantity": "3"}))
    create_quote.assert_awaited_once_with(s, {"merchant_id": "store_main", "sku": sku, "quantity": 3, "size": None})
    with pytest.raises(ToolError):
        agent._request_payment(s, cid)
    with pytest.raises(ToolError):
        asyncio.run(agent.confirm_devnet_quote(s, True, "stale-quote"))
    guard.pay.assert_not_called()
    payment = Mock(return_value={"status": "declined", "decline": {"code": "DEVNET_INSUFFICIENT_FUNDS",
                                                                  "message_ka": "თანხა არ კმარა."}})
    monkeypatch.setattr(agent, "_request_payment", payment)
    assert asyncio.run(agent.send(s, "მაწყობს")) == "თანხა არ კმარა."
    payment.assert_called_once_with(s, cid, devnet_confirmed=True)
    with pytest.raises(ToolError):
        asyncio.run(agent.confirm_devnet_quote(s, True, qid))


def test_primary_store_devnet_explicitly_enabled_only_with_mock_providers(demo, monkeypatch):
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("STORE_SOLANA_PRIMARY", "1")
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    assert solana_store_demo_enabled()
    assert payment_methods("store_main") == ["card_prepaid", "cash_on_delivery", "solana_devnet"]
    monkeypatch.setenv("PAYMENT_MODE", "sandbox")
    assert not solana_store_demo_enabled()


def test_demo_payer_is_opt_in_and_requires_exact_configured_signer(demo, monkeypatch):
    from solders.keypair import Keypair
    from common.merchants import ready_demo_payer
    from payment_adapter import store_devnet

    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("STORE_SOLANA_PRIMARY", "1")
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    monkeypatch.delenv("SOLANA_DEMO_PAYER_WALLET", raising=False)
    assert ready_demo_payer() is None
    expected = str(Keypair().pubkey())
    monkeypatch.setenv("SOLANA_DEMO_PAYER_WALLET", expected)
    assert ready_demo_payer() == expected

    class ReadOnlyRPC:
        def ensure_devnet(self):
            pass

        def blockhash(self):
            pytest.fail("a mismatched configured wallet must not reach signing")

    monkeypatch.setattr(store_devnet, "SolanaRpc", ReadOnlyRPC)
    monkeypatch.setattr(store_devnet, "load_keypair", lambda _role: Keypair())
    with pytest.raises(CheckoutError) as err:
        store_devnet.sign_devnet(*checked_terms(demo[0], 800))
    assert err.value.code == "DEVNET_PAYER_MISSING"
    monkeypatch.setenv("PAYMENT_MODE", "sandbox")
    assert ready_demo_payer() is None



def test_localhost_alias_normalizes_without_enabling_another_port(monkeypatch):
    from common.merchants import site_url
    monkeypatch.setenv("MY_STORE_URL", "http://localhost:8000/")
    assert site_url("store_main") == "http://127.0.0.1:8000"
    monkeypatch.setenv("MY_STORE_URL", "http://localhost:8010")
    assert site_url("store_main") == "http://localhost:8010"
