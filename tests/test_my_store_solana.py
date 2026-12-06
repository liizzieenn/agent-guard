"""ნამდვილი მაღაზია („ყველაფერი") Solana devnet-ით (PAYMENT_MODE=solana): აგენტი იხდის მაღაზიის რეგისტრირებულ
საფულეზე, მაღაზია tx-ს ქსელში თვითონ ამოწმებს, დაბრუნებისას SOL-ს მაღაზია აბრუნებს. ქსელი: საერთო FakeRpc."""
import dataclasses
import sqlite3
import sys
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

import firewall.api as firewall_api
import payment_adapter.api as adapter_api
from agent.clients import Guard, Merchants
from agent.loop import Session, ShoppingAgent
from common import solana as sol
from firewall.api import MandateDocSource
from mandate.api import create_app as mandate_app
from mandate.ports import DecisionVerifier, HttpDecisionVerifier, McpQuoteSource
from mandate.service import MandateService
from merchants.my_store import build_my_store
from payment_adapter.providers import SolanaDevnetProvider
from tests.test_agent import SVC_TOKEN, UI_TOKEN, FakeLLM
from tests.test_my_store import THERMOS, buy_script, run, store_user
from tests.test_solana import FakeRpc

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "my-store"))
from server.app import create_app as store_app  # pyright: ignore[reportMissingImports]
from server.config import load_settings  # pyright: ignore[reportMissingImports]
from server.solana_pay import StoreSolana  # pyright: ignore[reportMissingImports]


class Chain(FakeRpc):
    """FakeRpc + მაღაზიის ინტერფეისი (transaction): ერთი „ქსელი“ adapter-ისთვის და მაღაზიისთვის."""

    def transaction(self, sig):
        t = self.txs.get(sig)
        if t is None:
            return None
        return {"err": t["err"], "from": t.get("from"), "to": t.get("to"), "lamports": t.get("lamports", 0),
                "memos": [t["memo"]] if t.get("memo") else []}


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "agent_guard.db"))
    monkeypatch.setenv("PAYMENT_MODE", "solana")


@pytest.fixture
def world(tmp_path, monkeypatch):
    payer = sol.ensure_keypair("payer")
    chain = Chain({str(payer.pubkey()): sol.LAMPORTS_PER_SOL})
    store_sol = StoreSolana(tmp_path, rpc=chain)
    chain.balances[store_sol.address] = 10_000_000  # საკომისიო დაბრუნებისთვის
    settings = dataclasses.replace(load_settings(), database_path=tmp_path / "store.sqlite3",
                                   uploads_dir=tmp_path / "uploads", public_url="http://testserver",
                                   admin_email="", admin_password="", payment_mode="mock")
    store = store_app(settings, solana=store_sol)
    with sqlite3.connect(str(settings.database_path)) as conn:
        conn.execute("UPDATE store_settings SET value = '1' WHERE key = 'solana_enabled'")
    monkeypatch.setenv("SOLANA_WALLET_STORE_MAIN", store_sol.address)  # რეესტრი: ადმინის გვერდიდან გადაწერილი
    servers = {"store_main": build_my_store(TestClient(store))}
    quotes = McpQuoteSource(servers)
    svc = MandateService("mandate-k1", b"k", quotes, decisions=cast(DecisionVerifier, None))
    mandate = TestClient(mandate_app(svc, ui_token=UI_TOKEN, service_token=SVC_TOKEN))
    fw = TestClient(firewall_api.create_app(source=MandateDocSource(mandate, quotes), keys=("fw-k1", b"fw"),
                                            audit=lambda e: None, ui_token=UI_TOKEN))
    svc.decisions = HttpDecisionVerifier(fw)
    adapter = adapter_api.create_app(mandate, fw, service_token=SVC_TOKEN, stores={"store_main": TestClient(store)},
                                     audit=lambda e: None, provider=SolanaDevnetProvider(chain, confirm_timeout=0))
    guard = Guard(mandate, fw, TestClient(adapter), ui_token=UI_TOKEN)
    return store, chain, store_sol, guard, Merchants(servers), payer


def buy(world):
    store, chain, store_sol, guard, merchants, payer = world
    user = store_user(store)
    s = Session(trusted=["store_main"], store_accounts={"store_main": user.cookies["store_session"]})
    script = buy_script(s)
    del script[5]  # ბარათი არ სჭირდება: მეორე request_payment არ არის
    a = ShoppingAgent(guard, merchants, llm=FakeLLM(script))
    run(a.send(s, "ტერმოსი"))
    run(a.approve_intent(s, True))
    return a, s, user


def test_agent_pays_real_store_on_solana(world):
    store, chain, store_sol, *_ , payer = world
    a, s, user = buy(world)
    assert s.pending is None or s.pending.get("kind") != "card"  # ბარათი არ უთხოვია
    assert s.payment and s.payment["status"] == "captured"
    chain_info = s.payment["provider"]["chain"]
    tx = chain.txs[chain_info["signature"]]
    assert tx["to"] == store_sol.address and tx["from"] == str(payer.pubkey())
    [order] = user.get("/api/orders").json()["orders"]
    assert order["payment_method"] == "solana" and order["payment_status"] == "paid"
    assert tx["lamports"] == order["total_minor"] * 100_000 // 100
    assert tx["memo"].startswith(f"yvelaferi:order:{order['number']} agentguard:v1:pay:")
    assert "explorer.solana.com" in chain_info["explorer_url"]


def test_refund_returns_sol_from_store(world):
    store, chain, store_sol, *_ , payer = world
    a, s, user = buy(world)
    before = chain.balance(str(payer.pubkey()))
    a.llm = FakeLLM([[("request_refund", {"reason_code": "changed_mind"})], "კარგი."])
    run(a.send(s, "გადავიფიქრე"))
    assert s.payment["status"] == "refunded"
    refund = list(chain.txs.values())[-1]
    assert refund["from"] == store_sol.address and refund["to"] == str(payer.pubkey())
    assert chain.balance(str(payer.pubkey())) - before == refund["lamports"] > 0


def test_unregistered_store_wallet_is_blocked(world, monkeypatch):
    other = str(sol.Keypair().pubkey())
    monkeypatch.setenv("SOLANA_WALLET_STORE_MAIN", other)  # რეესტრში სხვა საფულეა → quote-ის მიმღები უცნობია
    store, chain, *_ = world
    a, s, user = buy(world)
    assert s.payment is None and not any(t.get("to") for t in chain.txs.values())  # ხელი არაფერზე მოუწერია
    pay = [e for e in s.events if e["kind"] == "tool" and e["name"] == "request_payment"][-1]["output"]
    assert pay["status"] == "blocked" and "PAYEE_MISMATCH" in pay["reason_codes"]
