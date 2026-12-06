"""Solana devnet-ით გადახდა (სატესტო ქსელი, ნამდვილი ფული არ მოძრაობს). mainnet აკრძალულია.

ნაკადი:
  1. შეკვეთა payment_method=solana → სტატუსი „გადახდის მოლოდინში“. მყიდველი (ან მისი აგენტი) ხედავს მაღაზიის
     საფულეს, თანხას lamports-ში და memo-ს (`yvelaferi:order:<ნომერი>`).
  2. მყიდველი აგზავნის გადარიცხვას devnet-ზე და გვაწვდის ტრანზაქციის signature-ს.
  3. მაღაზია თავად ამოწმებს ტრანზაქციას ქსელში: დადასტურებულია, მიმღები ჩვენი საფულეა, თანხა საკმარისია და
     memo ამ შეკვეთისაა. ერთი signature ორ შეკვეთაზე ვერ გამოიყენება (payments.pay_id UNIQUE).
  4. თანხის დაბრუნება: მაღაზია თავისი საფულიდან უგზავნის SOL-ს გადამხდელს (ხელს თვითონ აწერს).

მაღაზიის გასაღები: data/solana/store_wallet.json (solana CLI-ის ფორმატი; data/ git-ში არ ხვდება).
"""
from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path
from typing import Optional

import httpx
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.message import Message
from solders.pubkey import Pubkey
from solders.system_program import TransferParams, transfer
from solders.transaction import Transaction

DEVNET_RPC = "https://api.devnet.solana.com"
DEVNET_GENESIS = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"
MEMO_PROGRAM_ID = Pubkey.from_string("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr")
LAMPORTS_PER_SOL = 1_000_000_000


class SolanaPayError(Exception):
    pass


def memo_for(order_number) -> str:
    return f"yvelaferi:order:{order_number}"


def lamports_for(amount_minor: int, lamports_per_gel: int) -> int:
    return amount_minor * lamports_per_gel // 100


def explorer_tx(signature: str) -> str:
    return f"https://explorer.solana.com/tx/{signature}?cluster=devnet"


class JsonRpc:
    """devnet JSON-RPC. transaction() აბრუნებს გამარტივებულ ჩანაწერს: {err, from, to, lamports, memos}."""

    def __init__(self, url: Optional[str] = None, http: Optional[httpx.Client] = None):
        self.url = (url or os.environ.get("STORE_SOLANA_RPC_URL") or DEVNET_RPC).strip()
        if "mainnet" in self.url.lower():
            raise ValueError("Solana devnet only: STORE_SOLANA_RPC_URL must not point to mainnet")
        self.http = http or httpx.Client(timeout=15.0)
        self._devnet = False

    def call(self, method: str, *params):
        try:
            r = self.http.post(self.url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)})
            body = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SolanaPayError(f"Solana RPC მიუწვდომელია ({type(exc).__name__})") from exc
        if "error" in body:
            raise SolanaPayError(f"Solana RPC: {body['error'].get('message', method)}")
        return body.get("result")

    def ensure_devnet(self) -> None:
        if not self._devnet:
            if self.call("getGenesisHash") != DEVNET_GENESIS:
                raise SolanaPayError("RPC არ არის Solana devnet. მხოლოდ სატესტო ქსელი დაიშვება.")
            self._devnet = True

    def balance(self, address: str) -> int:
        self.ensure_devnet()
        return int(self.call("getBalance", address, {"commitment": "confirmed"})["value"])

    def transaction(self, signature: str) -> Optional[dict]:
        self.ensure_devnet()
        tx = self.call("getTransaction", signature, {"encoding": "jsonParsed", "commitment": "confirmed",
                                                    "maxSupportedTransactionVersion": 0})
        if not tx:
            return None
        out = {"err": tx.get("meta", {}).get("err") is not None, "from": None, "to": None, "lamports": 0, "memos": []}
        for ix in tx["transaction"]["message"]["instructions"]:
            parsed = ix.get("parsed")
            if ix.get("program") == "system" and isinstance(parsed, dict) and parsed.get("type") == "transfer":
                info = parsed["info"]
                out.update({"from": info["source"], "to": info["destination"], "lamports": int(info["lamports"])})
            elif ix.get("program") == "spl-memo" or ix.get("programId") == str(MEMO_PROGRAM_ID):
                out["memos"].append(parsed if isinstance(parsed, str) else str(parsed))
        return out

    def send(self, payer: Keypair, *, to: str, lamports: int, memo: Optional[str] = None) -> str:
        self.ensure_devnet()
        ixs = [transfer(TransferParams(from_pubkey=payer.pubkey(), to_pubkey=Pubkey.from_string(to),
                                       lamports=lamports))]
        if memo:
            ixs.append(Instruction(MEMO_PROGRAM_ID, memo.encode(), [AccountMeta(payer.pubkey(), True, False)]))
        bh = Hash.from_string(self.call("getLatestBlockhash", {"commitment": "confirmed"})["value"]["blockhash"])
        tx = Transaction([payer], Message.new_with_blockhash(ixs, payer.pubkey(), bh), bh)
        raw = base64.b64encode(bytes(tx)).decode("ascii")
        return str(self.call("sendTransaction", raw, {"encoding": "base64", "preflightCommitment": "confirmed"}))

    def wait(self, signature: str, timeout: float = 30.0) -> str:
        deadline = time.monotonic() + timeout
        while True:
            res = self.call("getSignatureStatuses", [signature], {"searchTransactionHistory": True})["value"][0]
            if res is not None:
                if res.get("err") is not None:
                    return "failed"
                if res.get("confirmationStatus") in ("confirmed", "finalized"):
                    return "confirmed"
            if time.monotonic() >= deadline:
                return "pending"
            time.sleep(1.0)


class StoreSolana:
    """მაღაზიის საფულე და შემოწმება. rpc ტესტებში იცვლება (transaction/send/wait/balance)."""

    def __init__(self, data_dir: Path, rpc=None):
        self.key_path = Path(data_dir) / "solana" / "store_wallet.json"
        self._rpc = rpc
        self._keypair: Optional[Keypair] = None

    @property
    def rpc(self):
        if self._rpc is None:
            self._rpc = JsonRpc()
        return self._rpc

    def keypair(self) -> Keypair:
        if self._keypair is None:
            if self.key_path.exists():
                self._keypair = Keypair.from_bytes(bytes(json.loads(self.key_path.read_text())))
            else:
                self.key_path.parent.mkdir(parents=True, exist_ok=True)
                kp = Keypair()
                self.key_path.write_text(json.dumps(list(bytes(kp))))
                self.key_path.chmod(0o600)
                self._keypair = kp
        return self._keypair

    @property
    def address(self) -> str:
        return str(self.keypair().pubkey())

    def balance(self) -> Optional[int]:
        try:
            return self.rpc.balance(self.address)
        except (SolanaPayError, ValueError):
            return None

    def verify_payment(self, signature: str, *, lamports: int, memo: str, expected_payer: str | None = None) -> dict:
        """ტრანზაქციის შემოწმება ქსელში. აბრუნებს {"from", "lamports"} ან SolanaPayError-ს ქართული ტექსტით."""
        try:
            tx = self.rpc.transaction(signature.strip())
        except ValueError as exc:
            raise SolanaPayError(str(exc)) from exc
        except SolanaPayError as exc:
            if "Invalid param" in str(exc):
                raise SolanaPayError("ტრანზაქციის signature არასწორია. დააკოპირე სრულად საფულიდან ან Explorer-იდან.") from exc
            raise
        if tx is None:
            raise SolanaPayError("ტრანზაქცია ქსელში ჯერ არ ჩანს. რამდენიმე წამში სცადე თავიდან.")
        if tx["err"]:
            raise SolanaPayError("ტრანზაქცია ქსელმა უარყო.")
        if tx["to"] != self.address:
            raise SolanaPayError("ტრანზაქციის მიმღები მაღაზიის საფულე არ არის.")
        if tx["lamports"] < lamports:
            raise SolanaPayError(f"გადახდილი თანხა ({tx['lamports']} lamports) ნაკლებია მოთხოვნილზე ({lamports}).")
        if expected_payer and tx["from"] != expected_payer:
            raise SolanaPayError("გადარიცხვა მიბმული საფულიდან არ შესრულებულა.")
        if expected_payer and tx["lamports"] != lamports:
            raise SolanaPayError("თანხა ზუსტად არ ემთხვევა შეკვეთის თანხას.")
        if not any(m.strip() in (memo, f"[{len(memo.encode())}] {memo}") for m in tx["memos"]):
            raise SolanaPayError(f"ტრანზაქციის memo ამ შეკვეთისა არ არის (უნდა შეიცავდეს „{memo}“).")
        return {"from": tx["from"], "lamports": tx["lamports"]}

    def refund(self, to: str, lamports: int, memo: str) -> str:
        """მაღაზია თვითონ აწერს ხელს და უბრუნებს SOL-ს გადამხდელს. აბრუნებს signature-ს."""
        try:
            sig = self.rpc.send(self.keypair(), to=to, lamports=lamports, memo=memo)
            status = self.rpc.wait(sig)
        except ValueError as exc:
            raise SolanaPayError(str(exc)) from exc
        if status != "confirmed":
            raise SolanaPayError("დაბრუნების ტრანზაქცია ვერ დადასტურდა (მაღაზიის საფულეში საკომისიოსთვის SOL ხომ არ აკლია?).")
        return sig
