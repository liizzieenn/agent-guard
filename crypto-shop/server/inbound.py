"""Devnet-only incoming checkout; verifying never signs or broadcasts."""
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import secrets
import time

from fastapi import Cookie, HTTPException, Response
from pydantic import BaseModel, Field
from solders.signature import Signature

LAMPORTS_PER_GEL = 100_000  # fixed demonstration rate, unrelated to market quotes
QUOTE_SECONDS = 600


class QuoteBody(BaseModel):
    symbol: str = Field(min_length=1, max_length=8)
    gel: Decimal = Field(ge=5, le=5000, decimal_places=2)


class ConfirmBody(BaseModel):
    signature: str = Field(min_length=64, max_length=88)


def verify(devnet, genesis, sig, quote):
    try:
        if devnet.rpc("getGenesisHash") != genesis:
            raise HTTPException(503, "გადახდის სერვისი Solana Devnet-ზე არ არის. არ გადარიცხო თანხა.")
        status = devnet.rpc("getSignatureStatuses", [sig], {"searchTransactionHistory": True})["value"][0]
        if not status or status.get("confirmationStatus") not in ("confirmed", "finalized"):
            raise HTTPException(409, "Devnet-ზე ტრანზაქცია ჯერ არ დასტურდება. ცოტა ხანში ისევ შეამოწმე.")
        if "err" not in status or status["err"] is not None:
            raise HTTPException(422, "Devnet-ზე ტრანზაქცია წარუმატებელია.")
        tx = devnet.rpc("getTransaction", sig, {
            "encoding": "jsonParsed", "commitment": "confirmed", "maxSupportedTransactionVersion": 0,
        })
        if not tx:
            raise HTTPException(409, "ტრანზაქციის დეტალები ჯერ არ ჩანს. ცოტა ხანში ისევ შეამოწმე.")
        meta = tx.get("meta") or {}
        if "err" not in meta or meta["err"] is not None:
            raise HTTPException(422, "ტრანზაქცია ვერ დადასტურდა.")
        transaction = tx.get("transaction") or {}
        if (transaction.get("signatures") or [None])[0] != sig:
            raise HTTPException(422, "ტრანზაქციის ხელმოწერა არ ემთხვევა.")
        block_time = tx.get("blockTime")
        if type(block_time) is not int or not quote["issued_at"] <= block_time < quote["expires_at"]:
            raise HTTPException(422, "ტრანზაქცია ამ შეკვეთის გადახდის ვადაში არ შესრულებულა.")
        instructions = transaction["message"]["instructions"]
        memos = [ix.get("parsed") for ix in instructions
                 if ix.get("programId") in ("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr", "Memo1UhkJRfHyvLMcVucJwxXeuD728EqVDDwQDxFMNo")]
        if memos != [quote["memo"]]:
            raise HTTPException(422, "ტრანზაქციას ამ შეკვეთის Memo არ აქვს.")
        transfers = []
        for ix in instructions:
            if ix.get("programId") != "11111111111111111111111111111111":
                continue
            parsed = ix.get("parsed") or {}
            info = parsed.get("info") or {}
            if parsed.get("type") in ("transfer", "transferWithSeed") and info.get("destination") == quote["wallet"]:
                transfers.append(info)
        if (len(transfers) != 1 or type(transfers[0].get("lamports")) is not int
                or transfers[0]["lamports"] != quote["lamports"] or transfers[0].get("source") == quote["wallet"]):
            raise HTTPException(422, "თანხა ან მიმღების საფულე შეკვეთას არ ემთხვევა.")
        # Reject payments which don't actually leave the shop with the quoted
        # amount (e.g. a transaction that also sends the funds back out).
        keys = transaction["message"]["accountKeys"]
        wallet_idx = next((i for i, key in enumerate(keys) if key["pubkey"] == quote["wallet"]), None)
        if (wallet_idx is None or
                meta["postBalances"][wallet_idx] - meta["preBalances"][wallet_idx] != quote["lamports"]):
            raise HTTPException(422, "მაღაზიის საფულეზე მოთხოვნილი თანხა არ ჩარიცხულა.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Devnet-ის შემოწმება ვერ მოხერხდა. ცოტა ხანში ისევ სცადე.") from None


def install(app, devnet, genesis, session_of, db, prices, coins, fee_percent):
    @app.post("/api/devnet/quote")
    def create_quote(body: QuoteBody, response: Response, crypto_session: str | None = Cookie(None)):
        sid = session_of(crypto_session, response)
        symbol = body.symbol.upper()
        if symbol not in coins:
            raise HTTPException(422, "ასეთი მონეტა არ გვაქვს.")
        try:
            if devnet.rpc("getGenesisHash") != genesis:
                raise ValueError("wrong network")
            wallet = devnet.address()
        except Exception:
            raise HTTPException(503, "Solana Devnet მიუწვდომელია. არ გადარიცხო თანხა.") from None
        price = prices()["prices"][symbol]["gel"]
        gel_minor = int(body.gel * 100)
        fee_minor = round(gel_minor * fee_percent / 100)
        amount = round((gel_minor - fee_minor) / 100 / price, coins[symbol][3])
        if amount <= 0:
            raise HTTPException(422, "ამ მონეტის საყიდლად თანხა გაზარდე.")
        quote_id = secrets.token_urlsafe(24)
        memo = f"crypto-shop:{quote_id}"
        lamports = gel_minor * LAMPORTS_PER_GEL // 100
        issued = int(time.time())
        expires = issued + QUOTE_SECONDS
        with closing(db()) as conn:
            conn.execute("""INSERT INTO devnet_quotes
                (id, session, symbol, gel_minor, fee_minor, price_gel, amount, wallet, lamports, memo, issued_at, expires_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (quote_id, sid, symbol, gel_minor, fee_minor, price, amount, wallet, lamports, memo, issued, expires))
        return {"id": quote_id, "network": "devnet", "wallet": wallet, "lamports": lamports,
                "sol": format(Decimal(lamports).scaleb(-9), "f"), "memo": memo, "expires_at": expires,
                "symbol": symbol, "amount": amount}

    def available_quote(conn, quote_id, sid):
        row = conn.execute("SELECT * FROM devnet_quotes WHERE id = ? AND session = ?", (quote_id, sid)).fetchone()
        if row is None:
            raise HTTPException(404, "შეკვეთა ვერ მოიძებნა.")
        if row["signature"]:
            raise HTTPException(409, "ეს შეკვეთა უკვე გადახდილია. იხილე პორტფელის ისტორია.")
        if row["expires_at"] <= time.time():
            raise HTTPException(410, "ამ შეკვეთის ვადა ამოიწურა.")
        return row

    @app.post("/api/devnet/quote/{quote_id}/confirm")
    def confirm_quote(quote_id: str, body: ConfirmBody, crypto_session: str | None = Cookie(None)):
        sig = body.signature
        try:
            if str(Signature.from_string(sig)) != sig:
                raise ValueError("noncanonical signature")
        except ValueError:
            raise HTTPException(422, "Solana-ს ტრანზაქციის ხელმოწერა არასწორია.") from None
        with closing(db()) as conn:
            quote = available_quote(conn, quote_id, crypto_session)
            if conn.execute("SELECT 1 FROM devnet_quotes WHERE signature = ?", (sig,)).fetchone():
                raise HTTPException(409, "ეს ტრანზაქცია უკვე გამოყენებულია.")
        verify(devnet, genesis, sig, quote)
        with closing(db()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            quote = available_quote(conn, quote_id, crypto_session)
            if conn.execute("SELECT 1 FROM devnet_quotes WHERE signature = ?", (sig,)).fetchone():
                raise HTTPException(409, "ეს ტრანზაქცია უკვე გამოყენებულია.")
            oid = conn.execute("""INSERT INTO orders
                (session, symbol, gel_minor, fee_minor, price_gel, amount, delivery, address, tx, note, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (crypto_session, quote["symbol"], quote["gel_minor"], quote["fee_minor"], quote["price_gel"],
                 quote["amount"], "custodial", None, sig, "გადახდილია სატესტო SOL-ით (Devnet).",
                 datetime.now(timezone.utc).isoformat(timespec="seconds"))).lastrowid
            conn.execute("UPDATE devnet_quotes SET signature=?, order_id=? WHERE id=?", (sig, oid, quote_id))
            conn.commit()
        return {"id": oid, "symbol": quote["symbol"], "amount": quote["amount"],
                "explorer": f"https://explorer.solana.com/tx/{sig}?cluster=devnet"}
