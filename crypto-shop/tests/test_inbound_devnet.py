from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from solders.keypair import Keypair

from server import app as shop

MEMO_PROGRAM = "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr"
SYSTEM_PROGRAM = "11111111111111111111111111111111"


def paid_orders():
    """ჩაწერილი (გადახდილი) შეკვეთები ბაზიდან: პორტფელის API აღარ არსებობს."""
    conn = shop.db()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM orders ORDER BY id")]
    finally:
        conn.close()


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    wallet = str(Keypair().pubkey())
    txes = {}
    calls = []
    net = {"genesis": shop.DEVNET_GENESIS}
    calls_lockless = calls  # append is atomic; ordering isn't required in concurrent checks

    def rpc(self, method, *params):
        calls_lockless.append(method)
        if method == "getGenesisHash":
            return net["genesis"]
        if method == "getSignatureStatuses":
            return {"value": [{"confirmationStatus": "confirmed", "err": None}] if params[0][0] in txes else [None]}
        if method == "getTransaction":
            return deepcopy(txes[params[0]])
        pytest.fail(f"Unexpected RPC or broadcast: {method}")

    def no_payout(*args):
        pytest.fail("inbound payments must not initiate payouts")

    monkeypatch.setattr(shop, "DATA", tmp_path)
    monkeypatch.setattr(shop.Devnet, "rpc", rpc)
    monkeypatch.setattr(shop.Devnet, "address", lambda self: wallet)
    monkeypatch.setattr(shop.Devnet, "send", no_payout)
    monkeypatch.setattr(shop, "prices", lambda: {
        "live": False, "prices": {s: {"gel": c[2], "change": 0.0} for s, c in shop.COINS.items()},
    })
    app = shop.create_app()
    client = TestClient(app)

    def new_quote(client=client):
        result = client.post("/api/devnet/quote", json={"symbol": "ETH", "gel": "50.00"})
        assert result.status_code == 200, result.text
        return result.json()

    def transaction(quote):
        payer = Keypair()
        source = str(payer.pubkey())
        sig = str(payer.sign_message(quote["memo"].encode()))
        txes[sig] = {
            "blockTime": quote["expires_at"] - 590,
            "meta": {"err": None, "preBalances": [100_000_000, 0],
                     "postBalances": [100_000_000 - quote["lamports"] - 5000, quote["lamports"]]},
            "transaction": {"signatures": [sig], "message": {
                "accountKeys": [{"pubkey": source}, {"pubkey": quote["wallet"]}],
                "instructions": [
                    {"programId": SYSTEM_PROGRAM, "parsed": {"type": "transfer", "info": {
                        "destination": quote["wallet"], "source": source, "lamports": quote["lamports"],
                    }}},
                    {"programId": MEMO_PROGRAM, "parsed": quote["memo"]},
                ],
            }},
        }
        return sig, txes[sig]

    return app, client, new_quote, transaction, net, calls


def confirm(client, quote, sig):
    return client.post(f"/api/devnet/quote/{quote['id']}/confirm", json={"signature": sig})


def test_success_credits_only_once(checkout):
    _, client, new_quote, transaction, _, _ = checkout
    quote = new_quote()
    assert quote["network"] == "devnet"
    assert quote["sol"] == "0.005000000"
    assert quote["lamports"] == 5_000_000
    assert paid_orders() == []
    sig, _ = transaction(quote)
    paid = confirm(client, quote, sig)
    assert paid.status_code == 200, paid.text
    assert paid.json()["amount"] == quote["amount"]
    assert paid.json()["explorer"].endswith("?cluster=devnet")
    assert confirm(client, quote, sig).status_code == 409
    assert confirm(client, new_quote(), sig).status_code == 409
    orders = paid_orders()
    assert len(orders) == 1
    assert orders[0]["delivery"] == "custodial"
    assert orders[0]["amount"] == quote["amount"]


def test_wrong_order_owner_does_not_call_rpc(checkout):
    app, client, new_quote, transaction, _, calls = checkout
    quote = new_quote()
    sig, _ = transaction(quote)
    outsider = TestClient(app)
    new_quote(outsider)
    before = len(calls)
    assert confirm(outsider, quote, sig).status_code == 404
    assert len(calls) == before
    assert confirm(client, quote, sig).status_code == 200


def test_wrong_network_stops_before_signature_check(checkout):
    _, client, new_quote, transaction, net, calls = checkout
    quote = new_quote()
    sig, _ = transaction(quote)
    net["genesis"] = "not-devnet"
    calls.clear()
    assert confirm(client, quote, sig).status_code == 503
    assert calls == ["getGenesisHash"]
    assert client.post("/api/devnet/quote", json={"symbol": "ETH", "gel": "50.00"}).status_code == 503
    assert paid_orders() == []


@pytest.mark.parametrize("corruption", ["amount", "memo", "recipient", "reverted", "outbound", "before-quote"])
def test_wrong_transaction_cannot_credit(checkout, corruption):
    _, client, new_quote, transaction, _, _ = checkout
    quote = new_quote()
    sig, tx = transaction(quote)
    ix, memo = tx["transaction"]["message"]["instructions"]
    info = ix["parsed"]["info"]
    if corruption == "amount":
        info["lamports"] -= 1
    elif corruption == "memo":
        memo["parsed"] = "wrong-order"
    elif corruption == "recipient":
        info["destination"] = str(Keypair().pubkey())
    elif corruption == "reverted":
        tx["meta"]["err"] = {"InstructionError": [0, "Custom"]}
    elif corruption == "outbound":
        tx["meta"]["postBalances"][1] = 0
    elif corruption == "before-quote":
        tx["blockTime"] -= 11
    assert confirm(client, quote, sig).status_code == 422
    assert paid_orders() == []


def test_concurrent_confirmation_credits_at_most_once(checkout):
    _, client, new_quote, transaction, _, _ = checkout
    quote = new_quote()
    sig, _ = transaction(quote)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: confirm(client, quote, sig).status_code, range(2)))
    assert sorted(results) == [200, 409]


def test_mock_card_still_works(checkout):
    _, client, _, _, _, calls = checkout
    buy = client.post("/api/buy", json={"symbol": "BTC", "gel": 50, "card_number": "4242 4242 4242 4242"})
    assert buy.status_code == 200
    assert buy.json()["delivery"] == "custodial"
    assert calls == []
