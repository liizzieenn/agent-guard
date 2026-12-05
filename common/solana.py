"""Solana devnet: საფულეები, JSON-RPC კლიენტი და ტრანზაქციები (გადარიცხვა + SPL Memo). მხოლოდ devnet.

უსაფრთხოება:
  - SOLANA_RPC_URL-ში mainnet აკრძალულია, ხოლო პირველ გამოძახებაზე ვამოწმებთ ქსელის genesis hash-ს:
    თუ ის devnet-ს არ ემთხვევა, არცერთ ტრანზაქციას არ ვაგზავნით (DEVNET_ONLY).
  - საიდუმლო გასაღებები ინახება .solana/keys/<name>.json-ში (solana CLI-ის ფორმატი, 64 ბაიტის მასივი),
    საქაღალდე git-ში არ ხვდება. სახელები: payer (მომხმარებლის/აგენტის საფულე), operator (აუდიტის anchor),
    store_a / store_b / store_c (მაღაზიები; დემოში custodial, რომ refund-ს ხელი მოვაწეროთ).

თანხა: დემოში ლარი გადაგვყავს devnet SOL-ში ფიქსირებული კურსით (SOLANA_LAMPORTS_PER_GEL, ნაგულისხმევი
100 000 lamports = 0.0001 SOL ერთ ლარზე), რომ faucet-ის 1 SOL ბევრ დემოს ეყოს. ეს არ არის რეალური კურსი.
"""
from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path

import httpx
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.message import Message
from solders.pubkey import Pubkey
from solders.system_program import TransferParams, transfer
from solders.transaction import Transaction

from common.config import env

DEVNET_RPC = "https://api.devnet.solana.com"
DEVNET_GENESIS = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"
MEMO_PROGRAM_ID = Pubkey.from_string("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr")
LAMPORTS_PER_SOL = 1_000_000_000
FEE_RESERVE_LAMPORTS = 10_000  # 1-2 ხელმოწერის საკომისიო (5000 lamports თითო)
ROOT = Path(__file__).resolve().parent.parent


class SolanaError(Exception):
    """RPC მიუწვდომელია, ქსელი devnet არ არის, ან ტრანზაქცია ვერ შესრულდა."""


# ---------------- საფულეები ----------------

def keys_dir() -> Path:
    return Path(env("SOLANA_KEYS_DIR", str(ROOT / ".solana" / "keys")))


def key_path(name: str) -> Path:
    return keys_dir() / f"{name}.json"


def load_keypair(name: str) -> Keypair | None:
    p = key_path(name)
    if not p.exists():
        return None
    return Keypair.from_bytes(bytes(json.loads(p.read_text(encoding="utf-8"))))


def ensure_keypair(name: str) -> Keypair:
    kp = load_keypair(name)
    if kp is None:
        kp = Keypair()
        p = key_path(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(list(bytes(kp))), encoding="utf-8")
        try:
            os.chmod(p, 0o600)
        except OSError:  # pragma: no cover — Windows
            pass
    return kp


def wallet_address(name: str) -> str | None:
    """საჯარო მისამართი: SOLANA_WALLET_<NAME> (თუ მითითებულია) ან .solana/keys/<name>.json-ის pubkey."""
    explicit = os.getenv(f"SOLANA_WALLET_{name.upper()}", "").strip()
    if explicit:
        return str(Pubkey.from_string(explicit))
    kp = load_keypair(name)
    return str(kp.pubkey()) if kp else None


def explorer_tx(signature: str) -> str:
    return f"https://explorer.solana.com/tx/{signature}?cluster=devnet"


def explorer_address(address: str) -> str:
    return f"https://explorer.solana.com/address/{address}?cluster=devnet"


def lamports_per_gel() -> int:
    return int(env("SOLANA_LAMPORTS_PER_GEL", "100000"))


def minor_to_lamports(amount_minor: int) -> int:
    """თეთრი → lamports დემოს ფიქსირებული კურსით."""
    return amount_minor * lamports_per_gel() // 100


# ---------------- ტრანზაქციები ----------------

def memo_ix(text: str, signer: Pubkey) -> Instruction:
    data = text.encode("utf-8")
    if len(data) > 500:
        raise ValueError("memo too long")
    return Instruction(MEMO_PROGRAM_ID, data, [AccountMeta(signer, True, False)])


def build_tx(payer: Keypair, blockhash: str, *, to: str | None = None, lamports: int = 0,
             memo: str | None = None) -> Transaction:
    ixs: list[Instruction] = []
    if to is not None and lamports > 0:
        ixs.append(transfer(TransferParams(from_pubkey=payer.pubkey(), to_pubkey=Pubkey.from_string(to),
                                           lamports=lamports)))
    if memo:
        ixs.append(memo_ix(memo, payer.pubkey()))
    if not ixs:
        raise ValueError("empty transaction")
    bh = Hash.from_string(blockhash)
    return Transaction([payer], Message.new_with_blockhash(ixs, payer.pubkey(), bh), bh)


class SolanaRpc:
    """მინიმალური JSON-RPC კლიენტი (httpx). ხელმოწერა ადგილზე ხდება solders-ით, გასაღები ქსელში არ მიდის."""

    def __init__(self, url: str | None = None, http: httpx.Client | None = None, *, check_genesis: bool = True):
        self.url = (url or env("SOLANA_RPC_URL", DEVNET_RPC)).strip()
        if "mainnet" in self.url.lower():
            raise ValueError("Solana devnet only: SOLANA_RPC_URL must not point to mainnet")
        self.http = http or httpx.Client(timeout=15.0)
        self._genesis_ok = not check_genesis

    def call(self, method: str, *params):
        try:
            r = self.http.post(self.url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)})
        except httpx.HTTPError as exc:
            raise SolanaError(f"RPC unreachable ({type(exc).__name__})") from exc
        try:
            body = r.json()
        except ValueError as exc:
            raise SolanaError(f"RPC {r.status_code}: non-JSON") from exc
        if r.status_code >= 400 or "error" in body:
            err = body.get("error") if isinstance(body, dict) else None
            raise SolanaError(f"RPC {method}: {(err or {}).get('message', r.status_code)}")
        return body.get("result")

    def ensure_devnet(self) -> None:
        if self._genesis_ok:
            return
        genesis = self.call("getGenesisHash")
        if genesis != DEVNET_GENESIS:
            raise SolanaError(f"DEVNET_ONLY: RPC genesis {genesis} is not Solana devnet")
        self._genesis_ok = True

    def balance(self, address: str) -> int:
        self.ensure_devnet()
        return int(self.call("getBalance", address, {"commitment": "confirmed"})["value"])

    def blockhash(self) -> str:
        return self.call("getLatestBlockhash", {"commitment": "confirmed"})["value"]["blockhash"]

    def send(self, payer: Keypair, *, to: str | None = None, lamports: int = 0, memo: str | None = None) -> str:
        """ხელს აწერს და აგზავნის. აბრუნებს signature-ს (დადასტურებას არ ელოდება)."""
        self.ensure_devnet()
        tx = build_tx(payer, self.blockhash(), to=to, lamports=lamports, memo=memo)
        raw = base64.b64encode(bytes(tx)).decode("ascii")
        return str(self.call("sendTransaction", raw, {"encoding": "base64", "preflightCommitment": "confirmed"}))

    def status(self, signature: str) -> str:
        """confirmed | failed | pending"""
        res = self.call("getSignatureStatuses", [signature], {"searchTransactionHistory": True})["value"][0]
        if res is None:
            return "pending"
        if res.get("err") is not None:
            return "failed"
        return "confirmed" if res.get("confirmationStatus") in ("confirmed", "finalized") else "pending"

    def wait(self, signature: str, timeout: float = 30.0, every: float = 1.0) -> str:
        deadline = time.monotonic() + timeout
        while True:
            s = self.status(signature)
            if s != "pending" or time.monotonic() >= deadline:
                return s
            time.sleep(every)

    def memos(self, signature: str) -> list[str]:
        """ტრანზაქციის memo ტექსტები (jsonParsed)."""
        tx = self.call("getTransaction", signature, {"encoding": "jsonParsed", "commitment": "confirmed",
                                                    "maxSupportedTransactionVersion": 0})
        if not tx:
            return []
        out = []
        for ix in tx["transaction"]["message"]["instructions"]:
            if ix.get("programId") == str(MEMO_PROGRAM_ID) or ix.get("program") == "spl-memo":
                parsed = ix.get("parsed")
                out.append(parsed if isinstance(parsed, str) else str(parsed))
        return out

    def airdrop(self, address: str, lamports: int) -> str:
        self.ensure_devnet()
        return str(self.call("requestAirdrop", address, lamports))
