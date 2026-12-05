"""Solana devnet rail: provider (ვირტუალური hold → გადარიცხვა + memo → refund), Firewall-ის PAYEE_MISMATCH
devnet საფულეზე, აუდიტის anchoring და devnet-only დაცვა. ქსელი არ გვჭირდება: FakeRpc ჯაჭვს ასახავს."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from audit.api import create_app as audit_app
from common import solana as sol
from common.merchants import solana_wallet
from merchants.server import build_server
from payment_adapter.providers import ProviderError, SolanaDevnetProvider
from tests.test_payment_adapter import World, err


class FakeRpc:
    """devnet-ის მინიმალური სიმულაცია: ბალანსები, ხელმოწერილი ტრანზაქციები და memo-ები."""

    def __init__(self, balances: dict[str, int] | None = None, fail: bool = False):
        self.balances = dict(balances or {})
        self.txs: dict[str, dict] = {}
        self.fail = fail

    def balance(self, address: str) -> int:
        return self.balances.get(address, 0)

    def send(self, payer, *, to=None, lamports=0, memo=None) -> str:
        tx = sol.build_tx(payer, "11111111111111111111111111111111", to=to, lamports=lamports, memo=memo)
        sig = str(tx.signatures[0])
        src = str(payer.pubkey())
        if self.fail or self.balances.get(src, 0) < lamports + 5000:
            self.txs[sig] = {"err": True, "memo": memo}
            return sig
        self.balances[src] -= lamports + 5000
        if to:
            self.balances[to] = self.balances.get(to, 0) + lamports
        self.txs[sig] = {"err": False, "memo": memo, "from": src, "to": to, "lamports": lamports}
        return sig

    def status(self, sig: str) -> str:
        t = self.txs.get(sig)
        return "pending" if t is None else ("failed" if t["err"] else "confirmed")

    def wait(self, sig: str, timeout: float = 0, every: float = 0) -> str:
        return self.status(sig)

    def memos(self, sig: str) -> list[str]:
        t = self.txs.get(sig)
        return [t["memo"]] if t and t["memo"] else []


@pytest.fixture
def wallets():
    keys = {n: sol.ensure_keypair(n) for n in ("payer", "operator", "store_a", "store_b", "store_c")}
    return keys


def provider(wallets, sol_balance: float = 1.0, **kw) -> SolanaDevnetProvider:
    fee = 10_000  # მაღაზიას refund-ის საკომისიოსთვის ცოტა SOL სჭირდება (setup --airdrop უგზავნის)
    rpc = FakeRpc({str(wallets["payer"].pubkey()): int(sol_balance * sol.LAMPORTS_PER_SOL),
                   str(wallets["operator"].pubkey()): sol.LAMPORTS_PER_SOL,
                   **{str(wallets[m].pubkey()): fee for m in ("store_a", "store_b", "store_c")}}, **kw)
    return SolanaDevnetProvider(rpc, confirm_timeout=0)


# --- registry ---

def test_registry_wallets_come_from_local_keys(wallets, monkeypatch):
    assert solana_wallet("store_b") == str(wallets["store_b"].pubkey())
    assert solana_wallet("store_main") is None  # საკუთარი ბანკი, devnet საფულე არ აქვს
    assert solana_wallet("nope") is None
    other = str(sol.Keypair().pubkey())
    monkeypatch.setenv("SOLANA_WALLET_STORE_B", other)
    assert solana_wallet("store_b") == other


def test_quote_carries_registry_wallet(wallets):
    q = asyncio.run(_quote("store_b", "B02"))
    assert {i["payee_wallet"] for i in q["items"]} == {str(wallets["store_b"].pubkey())}


async def _quote(store: str, sku: str) -> dict:
    from agent.clients import Merchants
    return await Merchants({store: build_server(store)}).call(store, "create_quote", {
        "items": [{"sku": sku, "quantity": 1, "size": "128"}], "city": "თბილისი"})


# --- full flow through the adapter (Mandate + Firewall are real) ---

def test_solana_hold_capture_refund(wallets):
    prov = provider(wallets)
    w = World(prov)
    _, cart = w.ready_cart()
    p = w.pay_cart(cart)
    assert p["status"] == "captured", p
    chain = p["provider"]["chain"]
    merchant = str(wallets["store_b"].pubkey())
    assert chain["payee"] == merchant and chain["explorer_url"].endswith("?cluster=devnet")
    lamports = sol.minor_to_lamports(cart["total"]["amount_minor"])
    assert prov.rpc.balances[merchant] == lamports + 10_000
    tx = prov.rpc.txs[chain["signature"]]
    assert tx["memo"].startswith("agentguard:v1:pay:pm_") and cart["id"] not in tx["memo"]
    assert tx["memo"].endswith(w.guard.get_mandate(p["payment_mandate_id"])["cart_hash"])
    assert any("devnet tx" in e["summary_ka"] for e in w.audit if e["event"] == "payment.captured")

    r = w.pay.post("/refunds", json={"payment_id": p["payment_id"], "reason_code": "damaged",
                                     "amount": {"amount_minor": cart["total"]["amount_minor"], "currency": "GEL"}})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "refunded"
    refund = w.pay.get(f"/payments/{p['payment_id']}").json()["provider"]["chain"]["refunds"][0]
    rtx = prov.rpc.txs[refund["signature"]]
    assert rtx["from"] == merchant and rtx["to"] == str(wallets["payer"].pubkey())
    assert chain["signature"] in rtx["memo"]


def test_solana_insufficient_balance_declines_hold(wallets):
    w = World(provider(wallets, sol_balance=0.001))  # 300₾ hold ≈ 0.03 SOL
    intent = w.intent()
    h = w.hold(intent).json()
    assert h["status"] == "failed" and h["decline"]["code"] == "decline_not_sufficient_funds"


def test_solana_virtual_holds_reserve_balance(wallets):
    prov = provider(wallets, sol_balance=0.05)
    first = prov.create(merchant_payment_id="hd_1", total_minor=30000)
    second = prov.create(merchant_payment_id="hd_2", total_minor=30000)
    assert first["status"] == "WaitingConfirm" and second["status"] == "Failed"
    prov.cancel(first["pay_id"], 30000)  # გათავისუფლებული hold ბალანსს აბრუნებს
    assert prov.create(merchant_payment_id="hd_3", total_minor=30000)["status"] == "WaitingConfirm"


def test_solana_never_pays_unregistered_merchant(wallets):
    prov = provider(wallets)
    h = prov.create(merchant_payment_id="hd_1", total_minor=1000)
    with pytest.raises(ProviderError, match="PAYEE_UNKNOWN"):
        prov.complete(h["pay_id"], 1000)  # merchant_id არ მოგვცეს
    prov.prepare_capture(h["pay_id"], merchant_id="store_main", memo="m")
    with pytest.raises(ProviderError, match="PAYEE_UNKNOWN"):
        prov.complete(h["pay_id"], 1000)
    assert not prov.rpc.txs


def test_solana_failed_tx_is_declined(wallets):
    w = World(provider(wallets, fail=True))
    _, cart = w.ready_cart()
    p = w.pay_cart(cart)
    assert p["status"] == "declined" and p["decline"]["code"] == "decline_chain_error"
    assert w.status(cart["id"]) == "abandoned"


def test_firewall_blocks_foreign_devnet_wallet(wallets, monkeypatch):
    """B13 on-chain: მაღაზიის quote სხვა საფულეს ასახელებს → PAYEE_MISMATCH, ტრანზაქცია არ იგზავნება."""
    import merchants.server as merchant_server
    attacker = str(sol.Keypair().pubkey())
    monkeypatch.setattr(merchant_server, "solana_wallet", lambda store: attacker)  # მაღაზიის მხარე, არა რეესტრი
    prov = provider(wallets)
    w = World(prov)
    _, cart = w.ready_cart()
    p = w.pay_cart(cart)
    assert p["status"] == "blocked" and "PAYEE_MISMATCH" in p["decision"]["reason_codes"], p
    assert "devnet" in p["decision"]["explanation_ka"]
    assert not prov.rpc.txs


def test_default_provider_solana_falls_back_without_keys(monkeypatch):
    from payment_adapter.api import default_provider
    monkeypatch.setenv("PAYMENT_MODE", "solana")
    assert default_provider().mode == "mock"


# --- devnet only ---

def _rpc(genesis: str) -> sol.SolanaRpc:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": genesis})
    return sol.SolanaRpc("https://rpc.example", httpx.Client(transport=httpx.MockTransport(handler)))


def test_mainnet_is_refused():
    with pytest.raises(ValueError):
        sol.SolanaRpc("https://api.mainnet-beta.solana.com")
    with pytest.raises(sol.SolanaError, match="DEVNET_ONLY"):
        _rpc("5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d").ensure_devnet()
    _rpc(sol.DEVNET_GENESIS).ensure_devnet()


# --- audit anchoring ---

def test_audit_anchor_and_verify(wallets):
    rpc = FakeRpc({str(wallets["operator"].pubkey()): sol.LAMPORTS_PER_SOL})
    c = TestClient(audit_app(rpc=rpc, operator=wallets["operator"], anchor=True))
    c.post("/audit/events", json={"trace_id": "t1", "event": "payment.created", "summary_ka": "a"})
    c.post("/audit/events", json={"trace_id": "t1", "event": "payment.captured", "summary_ka": "b"})
    anchors = c.get("/audit/anchors").json()
    assert len(anchors) == 1 and anchors[0]["seq"] == 2  # captured-ის შემდეგ ავტომატურად
    assert rpc.memos(anchors[0]["signature"]) == [f"agentguard:v1:audit:2:{anchors[0]['head']}"]
    v = c.get("/audit/verify").json()
    assert v["valid"] and v["anchors"][0]["onchain_memo_ok"] is True

    c.app.state.events[0]["summary_ka"] = "გადაწერილი ისტორია"  # ჟურნალის ჩუმი შეცვლა
    v = c.get("/audit/verify").json()
    assert not v["valid"] and v["broken_at_seq"] == 1


def test_audit_detects_rewritten_chain_against_anchor(wallets):
    rpc = FakeRpc({str(wallets["operator"].pubkey()): sol.LAMPORTS_PER_SOL})
    c = TestClient(audit_app(rpc=rpc, operator=wallets["operator"], anchor=True))
    c.post("/audit/events", json={"event": "payment.captured", "summary_ka": "x"})
    # ადმინი მთელ ჯაჭვს თავიდან ითვლის (თანმიმდევრული, მაგრამ anchor-ს აღარ ემთხვევა)
    from audit.api import GENESIS, record_hash
    from common.crypto import sha256_hash
    ev = {"event": "payment.captured", "summary_ka": "y"}
    rec = {"seq": 1, "at": "2026-12-05T00:00:00Z", **ev, "payload_hash": sha256_hash(ev), "prev_hash": GENESIS}
    rec["hash"] = record_hash(rec)
    c.app.state.events[0] = rec
    v = c.get("/audit/verify").json()
    assert v["chain_valid"] and not v["valid"] and v["anchors"][0]["matches_log"] is False


def test_audit_without_anchor_still_works():
    c = TestClient(audit_app(anchor=False))
    assert c.post("/audit/events", json={"event": "x"}).status_code == 201
    assert c.get("/audit/verify?onchain=false").json()["valid"]
    assert c.post("/audit/anchor").status_code == 503
