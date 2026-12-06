"""კრიპტოს ყიდვის საიტი (დემო). გაშვება crypto-shop საქაღალდიდან:

    ../.venv/bin/python -m uvicorn server.app:create_app --factory --port 8011

ფასები: CoinGecko (ლარში), თუ ინტერნეტი არ არის, დემო ფასები.
გადახდა: სატესტო ბარათი (ფული არ ჩამოიჭრება) ან Solana Devnet.
მიწოდება: SOL იგზავნება Solana devnet-ზე (სატესტო ქსელი) საიტის საფულიდან, თუ მისამართი მიუთითე.
დანარჩენი მონეტები (BTC, ETH, ...) იწერება საიტის შიდა (custodial) ბალანსზე.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx
from fastapi import Cookie, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .inbound import install as install_devnet_checkout

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("CRYPTO_DATA_DIR", ROOT / "data"))
COOKIE = "crypto_session"
FEE_PERCENT = 1.5
MIN_GEL, MAX_GEL = 5, 5000

COINS = {  # symbol: (coingecko id, სახელი, დემო ფასი ლარში, ათწილადები)
    "BTC": ("bitcoin", "Bitcoin", 255000.0, 8),
    "ETH": ("ethereum", "Ethereum", 9500.0, 6),
    "SOL": ("solana", "Solana", 420.0, 6),
    "USDT": ("tether", "Tether", 2.7, 2),
    "BNB": ("binancecoin", "BNB", 1700.0, 5),
    "XRP": ("ripple", "XRP", 6.5, 2),
    "DOGE": ("dogecoin", "Dogecoin", 0.95, 2),
    "TON": ("the-open-network", "Toncoin", 14.0, 3),
    "ADA": ("cardano", "Cardano", 2.4, 2),
    "LTC": ("litecoin", "Litecoin", 290.0, 5),
}

# ---------- ფასები ----------

_price_cache: dict = {"at": 0.0, "prices": {}, "live": False}


def prices() -> dict:
    if time.time() - _price_cache["at"] < 60 and _price_cache["prices"]:
        return _price_cache
    ids = ",".join(c[0] for c in COINS.values())
    try:
        r = httpx.get("https://api.coingecko.com/api/v3/simple/price",
                      params={"ids": ids, "vs_currencies": "gel", "include_24hr_change": "true"}, timeout=8)
        r.raise_for_status()
        body = r.json()
        out = {s: {"gel": float(body[c[0]]["gel"]), "change": round(float(body[c[0]].get("gel_24h_change") or 0), 2)}
               for s, c in COINS.items() if c[0] in body}
        if len(out) == len(COINS):
            _price_cache.update(at=time.time(), prices=out, live=True)
            return _price_cache
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        pass
    if not _price_cache["prices"]:
        _price_cache.update(prices={s: {"gel": c[2], "change": 0.0} for s, c in COINS.items()}, live=False)
    _price_cache["at"] = time.time() - 45  # 15 წამში ისევ ვცდით
    return _price_cache

# ---------- Solana devnet ----------

DEVNET_GENESIS = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"


class Devnet:
    def __init__(self):
        self.url = os.environ.get("CRYPTO_SOLANA_RPC_URL", "https://api.devnet.solana.com")
        if "mainnet" in self.url.lower():
            raise ValueError("მხოლოდ devnet")
        self.key_path = DATA / "hot_wallet.json"

    def keypair(self):
        from solders.keypair import Keypair
        if not self.key_path.exists():
            self.key_path.parent.mkdir(parents=True, exist_ok=True)
            self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
            self.key_path.chmod(0o600)
        return Keypair.from_bytes(bytes(json.loads(self.key_path.read_text())))

    def address(self) -> str:
        return str(self.keypair().pubkey())

    def rpc(self, method, *params):
        r = httpx.post(self.url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)}, timeout=15)
        body = r.json()
        if "error" in body:
            raise RuntimeError(body["error"].get("message", method))
        return body["result"]

    def balance(self) -> Optional[float]:
        try:
            return self.rpc("getBalance", self.address(), {"commitment": "confirmed"})["value"] / 1e9
        except Exception:
            return None

    def send(self, to: str, lamports: int) -> str:
        from solders.hash import Hash
        from solders.message import Message
        from solders.pubkey import Pubkey
        from solders.system_program import TransferParams, transfer
        from solders.transaction import Transaction
        if self.rpc("getGenesisHash") != DEVNET_GENESIS:
            raise RuntimeError("RPC არ არის devnet")
        kp = self.keypair()
        ix = transfer(TransferParams(from_pubkey=kp.pubkey(), to_pubkey=Pubkey.from_string(to), lamports=lamports))
        bh = Hash.from_string(self.rpc("getLatestBlockhash", {"commitment": "confirmed"})["value"]["blockhash"])
        tx = Transaction([kp], Message.new_with_blockhash([ix], kp.pubkey(), bh), bh)
        return str(self.rpc("sendTransaction", base64.b64encode(bytes(tx)).decode(),
                            {"encoding": "base64", "preflightCommitment": "confirmed"}))


def valid_solana_address(addr: str) -> bool:
    try:
        from solders.pubkey import Pubkey
        Pubkey.from_string(addr)
        return True
    except Exception:
        return False

# ---------- ბაზა ----------


def db() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATA / "crypto.sqlite3", isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY, session TEXT NOT NULL, symbol TEXT NOT NULL,
        gel_minor INTEGER NOT NULL, fee_minor INTEGER NOT NULL, price_gel REAL NOT NULL,
        amount REAL NOT NULL, delivery TEXT NOT NULL, address TEXT, tx TEXT, note TEXT, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS devnet_quotes (
        id TEXT PRIMARY KEY, session TEXT NOT NULL, symbol TEXT NOT NULL,
        gel_minor INTEGER NOT NULL, fee_minor INTEGER NOT NULL, price_gel REAL NOT NULL, amount REAL NOT NULL,
        wallet TEXT NOT NULL, lamports INTEGER NOT NULL, memo TEXT UNIQUE NOT NULL,
        issued_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, signature TEXT UNIQUE, order_id INTEGER
    );
    """)
    return conn


class BuyBody(BaseModel):
    symbol: str
    gel: float = Field(ge=MIN_GEL, le=MAX_GEL)
    card_number: str = Field(min_length=12, max_length=23)
    address: Optional[str] = Field(default=None, max_length=64)


def luhn_ok(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if len(digits) < 12:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def create_app() -> FastAPI:
    app = FastAPI(title="კრიპტო – ყიდვა", docs_url="/api/docs")
    devnet = Devnet()

    def session_of(sid: Optional[str], response: Response) -> str:
        if sid and len(sid) > 20:
            return sid
        sid = secrets.token_urlsafe(24)
        response.set_cookie(COOKIE, sid, max_age=365 * 86400, httponly=True, samesite="lax")
        return sid

    @app.get("/api/prices")
    def get_prices():
        p = prices()
        return {"live": p["live"], "fee_percent": FEE_PERCENT, "min_gel": MIN_GEL, "max_gel": MAX_GEL,
                "coins": [{"symbol": s, "name": c[1], "decimals": c[3], **p["prices"][s]} for s, c in COINS.items()]}

    @app.get("/api/portfolio")
    def portfolio(response: Response, crypto_session: Optional[str] = Cookie(None)):
        sid = session_of(crypto_session, response)
        conn = db()
        rows = conn.execute("SELECT * FROM orders WHERE session = ? ORDER BY id DESC", (sid,)).fetchall()
        conn.close()
        p = prices()["prices"]
        holdings: dict = {}
        for r in rows:
            if r["delivery"] == "custodial":
                holdings[r["symbol"]] = holdings.get(r["symbol"], 0) + r["amount"]
        return {"holdings": [{"symbol": s, "amount": a, "value_gel": round(a * p[s]["gel"], 2)} for s, a in holdings.items()],
                "orders": [{k: r[k] for k in r.keys() if k != "session"} for r in rows]}

    @app.get("/api/wallet")
    def wallet():
        return {"address": devnet.address(), "balance_sol": devnet.balance(), "network": "devnet"}

    @app.post("/api/buy")
    def buy(body: BuyBody, response: Response, crypto_session: Optional[str] = Cookie(None)):
        sid = session_of(crypto_session, response)
        symbol = body.symbol.upper()
        if symbol not in COINS:
            raise HTTPException(422, "ასეთი მონეტა არ გვაქვს.")
        if not luhn_ok(body.card_number):
            raise HTTPException(422, "ბარათის ნომერი არასწორია. ტესტისთვის: 4242 4242 4242 4242")
        if body.card_number.replace(" ", "").endswith("0002"):
            raise HTTPException(402, "ბანკმა უარყო გადახდა (სატესტო უარყოფის ბარათი).")
        price = prices()["prices"][symbol]["gel"]
        gel_minor = round(body.gel * 100)
        fee_minor = round(gel_minor * FEE_PERCENT / 100)
        amount = round((gel_minor - fee_minor) / 100 / price, COINS[symbol][3])
        delivery, address, tx, note = "custodial", None, None, None
        if body.address:
            address = body.address.strip()
            if symbol != "SOL":
                raise HTTPException(422, "გარე საფულეზე გაგზავნა ჯერ მხოლოდ SOL-ისთვისაა (devnet).")
            if not valid_solana_address(address):
                raise HTTPException(422, "Solana-ს მისამართი არასწორია.")
            try:
                tx = devnet.send(address, int(amount * 1e9))
                delivery = "devnet"
            except Exception as exc:
                note = f"devnet-ზე გაგზავნა ვერ მოხერხდა ({exc}); თანხა ჩაგერიცხა შიდა ბალანსზე."
        conn = db()
        oid = conn.execute(
            "INSERT INTO orders (session, symbol, gel_minor, fee_minor, price_gel, amount, delivery, address, tx, note,"
            " created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (sid, symbol, gel_minor, fee_minor, price, amount, delivery, address, tx, note,
             datetime.now(timezone.utc).isoformat(timespec="seconds"))).lastrowid
        conn.close()
        return {"id": oid, "symbol": symbol, "amount": amount, "price_gel": price, "fee_gel": fee_minor / 100,
                "delivery": delivery, "tx": tx, "note": note,
                "explorer": f"https://explorer.solana.com/tx/{tx}?cluster=devnet" if tx else None}

    install_devnet_checkout(app, devnet, DEVNET_GENESIS, session_of, db, prices, COINS, FEE_PERCENT)

    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    app.get("/", include_in_schema=False)(lambda: FileResponse(ROOT / "static" / "index.html"))
    return app
