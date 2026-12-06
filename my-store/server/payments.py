"""ბარათით გადახდა TBC E-Commerce (TPay) API-ით და სატესტო Mock პროვაიდერით.

TBC ნაკადი (https://developers.tbcbank.ge/docs/checkout-create-checkout-payment):
  1. POST /v1/tpay/access-token            -> access_token (apikey + client_id/client_secret)
  2. POST /v1/tpay/payments                -> payId + approval_url; მომხმარებელს გადავამისამართებთ ბანკის გვერდზე
  3. ბანკი POST-ს აგზავნის callbackUrl-ზე {"PaymentId": ...}; ჩვენ ვამოწმებთ GET /v1/tpay/payments/{payId}
  4. თანხის დაბრუნება: POST /v1/tpay/payments/{payId}/cancel {"amount": 12.50} (ნაწილობრივიც შეიძლება)
  5. გამოწერა: saveCard=true პირველ გადახდაზე -> recId; შემდეგ POST /v1/tpay/payments/execution
     (ბარათის შენახვას ბანკი merchant-ს ცალკე ურთავს); ბარათის წაშლა POST /v1/tpay/payments/{recId}/delete

Mock რეჟიმი იგივე ნაკადს იმეორებს, ოღონდ "ბანკის გვერდი" ჩვენი სერვერის გვერდია (ღილაკებით: გადახდა / უარყოფა).

Flitt რეჟიმი (STORE_PAYMENT_MODE=flitt): ბარათს ნამდვილი Flitt sandbox ჭრის (TBC-ის რეკომენდებული e-commerce,
საჯარო სატესტო მერჩანტი 1549901, გასაღებები არ სჭირდება). ბარათის გვერდი ისევ ჩვენია, ბარათი Flitt-ს
host-to-host გადაეცემა (/api/3dsecure_step1) და არსად ინახება. დაბრუნება: /api/reverse, გამოწერა: rectoken → /api/recurring.
"""
from __future__ import annotations

import hashlib
import ipaddress
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional, Protocol

import httpx

from .db import connect, now_iso

# TBC სტატუსი -> ჩვენი payment_status
TBC_TO_PAYMENT_STATUS = {
    "Created": "pending",
    "Processing": "pending",
    "WaitingConfirm": "pending",
    "PaymentCompletionProcessing": "pending",
    "Succeeded": "paid",
    "Failed": "failed",
    "Expired": "failed",
    "CancelPaymentProcessing": "paid",
    "Returned": "refunded",
    "PartialReturned": "partially_refunded",
}
FINAL_TBC_STATUSES = {"Succeeded", "Failed", "Expired", "Returned", "PartialReturned"}


def to_gel(amount_minor: int) -> float:
    return round(amount_minor / 100, 2)


class PaymentError(Exception):
    """ბანკი მიუწვდომელია ან უარი თქვა ოპერაციაზე."""


class PaymentProvider(Protocol):
    name: str

    def create(self, *, reference: str, title: str, description: str, amount_minor: int, return_url: str,
               callback_url: str, shipping_minor: int = 0, save_card: bool = False) -> dict:
        """-> {"pay_id", "status", "approval_url"}"""

    def get_status(self, pay_id: str) -> dict:
        """-> {"status", "result_code", "rec_id", "card_mask"}"""

    def refund(self, pay_id: str, amount_minor: int) -> dict:
        """-> {"status", "result_code"}"""

    def charge_saved(self, *, rec_id: str, amount_minor: int, reference: str) -> dict:
        """შენახული ბარათიდან ჩამოჭრა მომხმარებლის გარეშე -> {"pay_id", "status", "result_code"}"""

    def delete_card(self, rec_id: str) -> None:
        """შენახული ბარათის წაშლა"""


def _ascii(text: str, limit: int) -> str:
    """TBC-ის extra/description: მხოლოდ ლათინური (ANS) სიმბოლოები."""
    return "".join(ch for ch in text if 32 <= ord(ch) < 127)[:limit]


class TbcProvider:
    name = "tbc"

    def __init__(self, base_url: str, api_key: str, client_id: str, client_secret: str,
                 http: Optional[httpx.Client] = None):
        if not (api_key and client_id and client_secret):
            raise ValueError("TBC რეჟიმისთვის საჭიროა TBC_API_KEY, TBC_CLIENT_ID და TBC_CLIENT_SECRET (.env)")
        self.api_key, self.client_id, self.client_secret = api_key, client_id, client_secret
        self.http = http or httpx.Client(base_url=base_url, timeout=15.0)
        self._token = None  # (token, expires_monotonic)
        self._lock = threading.Lock()

    def _headers(self) -> dict:
        with self._lock:
            if self._token is None or self._token[1] <= time.monotonic() + 60:
                response = self.http.post(
                    "/v1/tpay/access-token", headers={"apikey": self.api_key},
                    data={"client_id": self.client_id, "client_secret": self.client_secret})
                body = self._json(response)
                self._token = (body["access_token"], time.monotonic() + float(body.get("expires_in", 3600)))
            return {"apikey": self.api_key, "Authorization": f"Bearer {self._token[0]}"}

    @staticmethod
    def _json(response: httpx.Response) -> dict:
        if response.status_code >= 400:
            detail = ""
            try:
                body = response.json()
                detail = body.get("resultCode") or body.get("detail") or body.get("title") or ""
            except ValueError:
                detail = response.text[:200]
            raise PaymentError(f"TBC {response.status_code}: {detail}")
        try:
            return response.json() if response.content else {}
        except ValueError as exc:
            raise PaymentError("TBC-მ უცნობი ფორმატის პასუხი დააბრუნა") from exc

    def _send(self, method: str, url: str, **kwargs) -> dict:
        try:
            return self._json(self.http.request(method, url, headers=self._headers(), **kwargs))
        except httpx.HTTPError as exc:
            raise PaymentError(f"TBC მიუწვდომელია ({type(exc).__name__})") from exc

    def create(self, *, reference: str, title: str, description: str, amount_minor: int, return_url: str,
               callback_url: str, shipping_minor: int = 0, save_card: bool = False) -> dict:
        body = {
            "amount": {"currency": "GEL", "total": to_gel(amount_minor),
                       "subTotal": to_gel(amount_minor - shipping_minor), "tax": 0,
                       "shipping": to_gel(shipping_minor)},
            "returnurl": return_url,
            "callbackUrl": callback_url,
            "merchantPaymentId": _ascii(reference, 50),
            "extra": _ascii(title, 25),                # ამონაწერში ჩანს, მაქს. 25 ლათინური სიმბოლო
            "description": _ascii(description, 30),    # მაქს. 30 სიმბოლო
            "language": "KA",
            "expirationMinutes": 12,
            "preAuth": False,
        }
        if save_card:
            body["saveCard"] = True  # ბანკი ბარათს ინახავს და recId-ს გვიბრუნებს
        result = self._send("POST", "/v1/tpay/payments", json=body)
        approval_url = next((link.get("uri") for link in result.get("links") or []
                             if link.get("rel") == "approval_url"), None)
        if not result.get("payId") or not approval_url:
            raise PaymentError("TBC-მ გადახდის ბმული არ დააბრუნა")
        return {"pay_id": result["payId"], "status": result.get("status", "Created"), "approval_url": approval_url}

    def get_status(self, pay_id: str) -> dict:
        result = self._send("GET", f"/v1/tpay/payments/{pay_id}")
        card = result.get("recurringCard") or {}
        return {"status": result.get("status"), "result_code": result.get("resultCode"),
                "rec_id": card.get("recId"), "card_mask": card.get("cardMask")}

    def refund(self, pay_id: str, amount_minor: int) -> dict:
        self._send("POST", f"/v1/tpay/payments/{pay_id}/cancel", json={"amount": to_gel(amount_minor)})
        return self.get_status(pay_id)

    def charge_saved(self, *, rec_id: str, amount_minor: int, reference: str) -> dict:
        result = self._send("POST", "/v1/tpay/payments/execution", json={
            "recId": rec_id,
            "money": {"amount": to_gel(amount_minor), "currency": "GEL"},
            "preAuth": False,
            "initiator": "merchant",   # ჩვენ ვიწყებთ (ყოველთვიური), არა მომხმარებელი
            "merchantPaymentId": _ascii(reference, 50),
            "extra": "Subscription",
        })
        if not result.get("payId"):
            raise PaymentError("TBC-მ გადახდის ნომერი არ დააბრუნა")
        return {"pay_id": result["payId"], "status": result.get("status", "Processing"),
                "result_code": result.get("resultCode")}

    def delete_card(self, rec_id: str) -> None:
        self._send("POST", f"/v1/tpay/payments/{rec_id}/delete")


class MockProvider:
    """სატესტო "ბანკი". მონაცემებს ინახავს იმავე ბაზაში (mock_tbc_payments), რომ სერვერის
    გადატვირთვის შემდეგაც იმუშაოს დაბრუნებამ."""

    name = "mock"

    def __init__(self, database_path: Path, public_url: str):
        self.database_path = database_path
        self.public_url = public_url
        conn = self._conn()
        conn.execute(
            "CREATE TABLE IF NOT EXISTS mock_tbc_payments (pay_id TEXT PRIMARY KEY, amount_minor INTEGER NOT NULL,"
            " refunded_minor INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL, return_url TEXT NOT NULL,"
            " order_number INTEGER NOT NULL, created_at TEXT NOT NULL)")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(mock_tbc_payments)")}
        for column, definition in (("title", "TEXT"), ("save_card", "INTEGER NOT NULL DEFAULT 0"), ("rec_id", "TEXT")):
            if column not in columns:
                conn.execute(f"ALTER TABLE mock_tbc_payments ADD COLUMN {column} {definition}")
        conn.execute("CREATE TABLE IF NOT EXISTS mock_tbc_cards (rec_id TEXT PRIMARY KEY, card_mask TEXT NOT NULL,"
                     " active INTEGER NOT NULL DEFAULT 1, decline_next INTEGER NOT NULL DEFAULT 0)")
        conn.close()

    def _conn(self) -> sqlite3.Connection:
        return connect(self.database_path)

    def _row(self, conn: sqlite3.Connection, pay_id: str) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM mock_tbc_payments WHERE pay_id = ?", (pay_id,)).fetchone()
        if row is None:
            raise PaymentError("გადახდა ვერ მოიძებნა")
        return row

    def create(self, *, reference: str, title: str, description: str, amount_minor: int, return_url: str,
               callback_url: str, shipping_minor: int = 0, save_card: bool = False) -> dict:
        pay_id = "mock-" + secrets.token_hex(8)
        conn = self._conn()
        try:
            conn.execute(
                "INSERT INTO mock_tbc_payments (pay_id, amount_minor, status, return_url, order_number, title,"
                " save_card, created_at) VALUES (?, ?, 'Created', ?, 0, ?, ?, ?)",
                (pay_id, amount_minor, return_url, title, int(save_card), now_iso()))
        finally:
            conn.close()
        return {"pay_id": pay_id, "status": "Created",
                "approval_url": f"{self.public_url}/api/payments/mock/{pay_id}"}

    def describe(self, pay_id: str) -> sqlite3.Row:
        conn = self._conn()
        try:
            return self._row(conn, pay_id)
        finally:
            conn.close()

    def decide(self, pay_id: str, approve: bool, card_mask: str = "411111******1111") -> str:
        """"ბანკის გვერდზე" ღილაკის დაჭერა. აბრუნებს return_url-ს."""
        conn = self._conn()
        try:
            row = self._row(conn, pay_id)
            if row["status"] == "Created":
                rec_id = None
                if approve and row["save_card"]:
                    rec_id = "mockrec-" + secrets.token_hex(8)
                    conn.execute("INSERT INTO mock_tbc_cards (rec_id, card_mask) VALUES (?, ?)",
                                 (rec_id, card_mask))
                conn.execute("UPDATE mock_tbc_payments SET status = ?, rec_id = ? WHERE pay_id = ?",
                             ("Succeeded" if approve else "Failed", rec_id, pay_id))
            return row["return_url"]
        finally:
            conn.close()

    def get_status(self, pay_id: str) -> dict:
        row = self.describe(pay_id)
        return {"status": row["status"], "result_code": "declined_by_user" if row["status"] == "Failed" else None,
                "rec_id": row["rec_id"], "card_mask": "411111******1111" if row["rec_id"] else None}

    def charge_saved(self, *, rec_id: str, amount_minor: int, reference: str) -> dict:
        conn = self._conn()
        try:
            card = conn.execute("SELECT * FROM mock_tbc_cards WHERE rec_id = ?", (rec_id,)).fetchone()
            if card is None or not card["active"]:
                raise PaymentError("TBC 400: card_not_found")
            status = "Failed" if card["decline_next"] else "Succeeded"
            conn.execute("UPDATE mock_tbc_cards SET decline_next = 0 WHERE rec_id = ?", (rec_id,))
            pay_id = "mock-" + secrets.token_hex(8)
            conn.execute(
                "INSERT INTO mock_tbc_payments (pay_id, amount_minor, status, return_url, order_number, title,"
                " created_at) VALUES (?, ?, ?, '', 0, 'Subscription renewal', ?)",
                (pay_id, amount_minor, status, now_iso()))
            return {"pay_id": pay_id, "status": status,
                    "result_code": "insufficient_funds" if status == "Failed" else None}
        finally:
            conn.close()

    def delete_card(self, rec_id: str) -> None:
        conn = self._conn()
        try:
            conn.execute("UPDATE mock_tbc_cards SET active = 0 WHERE rec_id = ?", (rec_id,))
        finally:
            conn.close()

    def decline_next_charge(self, rec_id: str) -> None:
        """ტესტებისთვის: შემდეგი ავტომატური ჩამოჭრა უარყოფილი იქნება (მაგ. ბარათზე თანხა არაა)."""
        conn = self._conn()
        try:
            conn.execute("UPDATE mock_tbc_cards SET decline_next = 1 WHERE rec_id = ?", (rec_id,))
        finally:
            conn.close()

    def refund(self, pay_id: str, amount_minor: int) -> dict:
        conn = self._conn()
        try:
            row = self._row(conn, pay_id)
            if row["status"] not in ("Succeeded", "PartialReturned"):
                raise PaymentError("დაბრუნება შესაძლებელია მხოლოდ გადახდილ თანხაზე")
            refunded = row["refunded_minor"] + amount_minor
            if refunded > row["amount_minor"]:
                raise PaymentError("დასაბრუნებელი თანხა აღემატება გადახდილს")
            status = "Returned" if refunded >= row["amount_minor"] else "PartialReturned"
            conn.execute("UPDATE mock_tbc_payments SET refunded_minor = ?, status = ? WHERE pay_id = ?",
                         (refunded, status, pay_id))
            return {"status": status, "result_code": None}
        finally:
            conn.close()


FLITT_URL = "https://pay.flitt.com"
FLITT_TEST_MERCHANT_ID = 1549901  # https://docs.flitt.com/api/testing (სხვა merchant_id აქ აკრძალულია)
FLITT_TEST_SECRET = "test"


def flitt_signature(secret: str, params: dict) -> str:
    """sha1(secret|მნიშვნელობები ველების ანბანური რიგით); ცარიელი ველები გამოტოვებულია."""
    values = [str(params[k]) for k in sorted(params) if k != "signature" and params[k] not in ("", None)]
    return hashlib.sha1("|".join([secret, *values]).encode("utf-8")).hexdigest()


class FlittProvider(MockProvider):
    """ნამდვილი Flitt sandbox. შეკვეთები ლოკალურადაც იწერება (mock_tbc_payments), რომ დაბრუნება და
    გამოწერა იგივე ცხრილებით იმუშაოს; სტატუსის წყარო Flitt-ია.

    სატესტო ბარათები (ვადა/CVC ნებისმიერი): 4444 5555 1111 6666 გადის, 4000 0000 0000 0002 და
    4444 1111 5555 6666 უარყოფილია. 3D Secure-იანი ბარათი (მაგ. 4111…) აქ უარყოფილია: ბანკის გვერდზე
    გადამისამართება ამ დემოში არ გვაქვს.
    """

    name = "flitt"
    page = "card"

    def __init__(self, database_path: Path, public_url: str, http: Optional[httpx.Client] = None):
        super().__init__(database_path, public_url)
        self.http = http or httpx.Client(base_url=FLITT_URL, timeout=20.0)
        conn = self._conn()
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(mock_tbc_payments)")}
        if "result_code" not in columns:
            conn.execute("ALTER TABLE mock_tbc_payments ADD COLUMN result_code TEXT")
        conn.close()

    def _call(self, path: str, params: dict) -> dict:
        request = {**params, "merchant_id": FLITT_TEST_MERCHANT_ID}
        request["signature"] = flitt_signature(FLITT_TEST_SECRET, request)
        try:
            response = self.http.post(path, json={"request": request})
            body = response.json().get("response") or {}
        except (httpx.HTTPError, ValueError) as exc:
            raise PaymentError(f"Flitt მიუწვდომელია ({type(exc).__name__})") from exc
        if body.get("response_status") != "success":
            raise PaymentError(f"Flitt {body.get('error_code', response.status_code)}: {body.get('error_message', '')}")
        return body

    def create(self, *, reference: str, title: str, description: str, amount_minor: int, return_url: str,
               callback_url: str, shipping_minor: int = 0, save_card: bool = False) -> dict:
        result = super().create(reference=reference, title=title, description=description, amount_minor=amount_minor,
                                return_url=return_url, callback_url=callback_url, save_card=save_card)
        pay_id = "flitt-" + secrets.token_hex(8)  # Flitt-ის order_id: სატესტო მერჩანტი საერთოა, ამიტომ შემთხვევითი
        conn = self._conn()
        try:
            conn.execute("UPDATE mock_tbc_payments SET pay_id = ? WHERE pay_id = ?", (pay_id, result["pay_id"]))
        finally:
            conn.close()
        return {"pay_id": pay_id, "status": "Created", "approval_url": f"{self.public_url}/api/payments/card/{pay_id}"}

    def charge_card(self, pay_id: str, number: str, expiry: str, cvc: str, client_ip: str = "") -> str:
        """ბარათის გვერდის „გადახდა": Flitt ჭრის. აბრუნებს return_url-ს. მეორედ დაჭერა თავიდან არ ჭრის."""
        row = self.describe(pay_id)
        if row["status"] != "Created":
            return row["return_url"]
        try:
            ipaddress.ip_address(client_ip)
        except ValueError:
            client_ip = "127.0.0.1"
        month, year = expiry.replace(" ", "").split("/")
        params = {"order_id": pay_id, "order_desc": _ascii(row["title"] or "Order", 60) or "Order",
                  "amount": row["amount_minor"], "currency": "GEL", "card_number": number, "cvv2": cvc,
                  "expiry_date": f"{month}{year}", "client_ip": client_ip}
        if row["save_card"]:
            params["required_rectoken"] = "Y"
        body = self._call("/api/3dsecure_step1", params)
        approved = body.get("order_status") == "approved"
        code = None if approved else ("3ds_required" if body.get("acs_url") else f"flitt_{body.get('response_code')}")
        rec_id = body.get("rectoken") if approved and row["save_card"] else None
        conn = self._conn()
        try:
            if rec_id:
                conn.execute("INSERT OR REPLACE INTO mock_tbc_cards (rec_id, card_mask) VALUES (?, ?)",
                             (rec_id, body.get("masked_card") or "******"))
            conn.execute("UPDATE mock_tbc_payments SET status = ?, result_code = ?, rec_id = ? WHERE pay_id = ?",
                         ("Succeeded" if approved else "Failed", code, rec_id, pay_id))
        finally:
            conn.close()
        return row["return_url"]

    @staticmethod
    def _status(body: dict) -> str:
        order, refunded = body.get("order_status"), int(body.get("reversal_amount") or 0)
        if order == "approved":
            if refunded:
                return "Returned" if refunded >= int(body.get("actual_amount") or 0) else "PartialReturned"
            return "Succeeded"
        return {"reversed": "Returned", "declined": "Failed", "expired": "Expired"}.get(order, "Processing")

    def get_status(self, pay_id: str) -> dict:
        row = self.describe(pay_id)
        status, code = row["status"], row["result_code"]
        if status in ("Succeeded", "PartialReturned"):  # Flitt-მა ჩამოჭრა: საბოლოო სტატუსი იქიდან
            status = self._status(self._call("/api/status/order_id", {"order_id": pay_id}))
        elif status == "Failed" and code is None:  # მომხმარებელმა გვერდზე „უარყოფა" დააჭირა, Flitt-მდე არ მისულა
            code = "declined_by_user"
        card = None
        if row["rec_id"]:
            conn = self._conn()
            try:
                found = conn.execute("SELECT card_mask FROM mock_tbc_cards WHERE rec_id = ?", (row["rec_id"],)).fetchone()
                card = found["card_mask"] if found else None
            finally:
                conn.close()
        return {"status": status, "result_code": code, "rec_id": row["rec_id"], "card_mask": card}

    def refund(self, pay_id: str, amount_minor: int) -> dict:
        row = self.describe(pay_id)
        if row["status"] not in ("Succeeded", "PartialReturned"):
            raise PaymentError("დაბრუნება შესაძლებელია მხოლოდ გადახდილ თანხაზე")
        if row["refunded_minor"] + amount_minor > row["amount_minor"]:
            raise PaymentError("დასაბრუნებელი თანხა აღემატება გადახდილს")
        body = self._call("/api/reverse/order_id", {"order_id": pay_id, "amount": amount_minor, "currency": "GEL"})
        if body.get("reverse_status") != "approved":
            raise PaymentError(f"Flitt-მა დაბრუნება არ დაადასტურა ({body.get('response_description') or 'declined'})")
        refunded = row["refunded_minor"] + amount_minor
        status = "Returned" if refunded >= row["amount_minor"] else "PartialReturned"
        conn = self._conn()
        try:
            conn.execute("UPDATE mock_tbc_payments SET refunded_minor = ?, status = ? WHERE pay_id = ?",
                         (refunded, status, pay_id))
        finally:
            conn.close()
        return {"status": status, "result_code": None}

    def charge_saved(self, *, rec_id: str, amount_minor: int, reference: str) -> dict:
        conn = self._conn()
        try:
            card = conn.execute("SELECT * FROM mock_tbc_cards WHERE rec_id = ?", (rec_id,)).fetchone()
            if card is None or not card["active"]:
                raise PaymentError("Flitt 400: card_not_found")
            decline_next = bool(card["decline_next"])
            conn.execute("UPDATE mock_tbc_cards SET decline_next = 0 WHERE rec_id = ?", (rec_id,))
        finally:
            conn.close()
        pay_id = "flitt-" + secrets.token_hex(8)
        if decline_next:  # ტესტებისთვის (decline_next_charge): ბანკამდე არ მივდივართ
            status, code = "Failed", "insufficient_funds"
        else:
            body = self._call("/api/recurring", {"order_id": pay_id, "order_desc": _ascii(reference, 60) or "Subscription",
                                                 "amount": amount_minor, "currency": "GEL", "rectoken": rec_id})
            approved = body.get("order_status") == "approved"
            status, code = ("Succeeded", None) if approved else ("Failed", f"flitt_{body.get('response_code')}")
        conn = self._conn()
        try:
            conn.execute(
                "INSERT INTO mock_tbc_payments (pay_id, amount_minor, status, return_url, order_number, title,"
                " result_code, created_at) VALUES (?, ?, ?, '', 0, 'Subscription renewal', ?, ?)",
                (pay_id, amount_minor, status, code, now_iso()))
        finally:
            conn.close()
        return {"pay_id": pay_id, "status": status, "result_code": code}


def build_provider(settings) -> PaymentProvider:
    if settings.payment_mode == "tbc":
        return TbcProvider(settings.tbc_base_url, settings.tbc_api_key, settings.tbc_client_id,
                           settings.tbc_client_secret)
    if settings.payment_mode == "mock":
        return MockProvider(settings.database_path, settings.public_url)
    if settings.payment_mode == "flitt":
        return FlittProvider(settings.database_path, settings.public_url)
    raise ValueError("STORE_PAYMENT_MODE უნდა იყოს mock, flitt ან tbc")
