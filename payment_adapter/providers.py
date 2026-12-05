"""გადახდის პროვაიდერები: Mock (ნაგულისხმევი) და TBC Checkout sandbox.

v0.2 ნაკადი ორ ნაბიჯად (preAuth):
  1. create  — ბანკი თანხას ბლოკავს (hold). სტატუსი WaitingConfirm = authorized.
  2. complete — დაბლოკილიდან ვჭრით კალათის თანხას (≤ hold). Succeeded = captured.
  cancel — თანხის დაბრუნება (refund) ჩამოჭრილიდან.

ორივე პროვაიდერი აბრუნებს TBC-ის „ნედლ" სტატუსს; შიდა სტატუსზე გადაყვანა contracts/tbc_status_map.json-ით.

Mock წესები (contracts/mock_rules.json), amount_minor % 100-ის მიხედვით (ვრცელდება hold-ზეც და ჩამოჭრაზეც):
  00/სხვა → წარმატება, 13 → Failed (არასაკმარისი თანხა), 66 → Failed (fraud),
  77 → წარმატება, მაგრამ callback არ მოდის: სტატუსი შუალედური რჩება, სანამ GET status-ს არ ვიკითხავთ.

დემოსთვის: POST /admin/demo/decline (მხოლოდ mock) ბანკი შემდეგ ჩამოჭრას უარყოფს თანხის მიუხედავად.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Protocol

import httpx

CONTRACTS = Path(__file__).resolve().parent.parent / "contracts"
STATUS_MAP: dict[str, str] = json.loads((CONTRACTS / "tbc_status_map.json").read_text(encoding="utf-8"))
MOCK_RULES: dict = json.loads((CONTRACTS / "mock_rules.json").read_text(encoding="utf-8"))


def gel_decimal(minor: int) -> float:
    return round(minor / 100, 2)


class ProviderError(Exception):
    """პროვაიდერი მიუწვდომელია, უარი თქვა ოპერაციაზე ან უცნაური პასუხი დააბრუნა."""


class Provider(Protocol):
    mode: str

    def create(self, *, merchant_payment_id: str, total_minor: int, subtotal_minor: int, shipping_minor: int,
               currency: str, return_url: str, callback_url: str, expiration_minutes: int) -> dict:
        """preAuth hold. → {"pay_id", "status" (TBC), "result_code", "approval_url"}"""

    def complete(self, pay_id: str, amount_minor: int) -> dict:
        """hold-იდან ჩამოჭრა. → {"status" (TBC), "result_code"}"""

    def get_status(self, pay_id: str) -> dict:
        """→ {"status" (TBC), "result_code"}"""

    def cancel(self, pay_id: str, amount_minor: int) -> dict:
        """დაბრუნება, ან ჩამოუჭრელი hold-ის გათავისუფლება. → {"status" (TBC), "result_code"}"""


class MockProvider:
    mode = "mock"

    def __init__(self, rules: dict | None = None):
        self.rules = (rules or MOCK_RULES)["by_amount_minor_mod_100"]
        self.payments: dict[str, dict] = {}
        self.forced: dict | None = None  # დემო: შემდეგი ჩამოჭრა (completion) ბანკმა უარყოს

    def force_next_decline(self, result_code: str | None) -> None:
        self.forced = {"status": "Failed", "resultCode": result_code} if result_code else None

    def _rule(self, amount_minor: int) -> dict:
        return self.rules.get(f"{amount_minor % 100:02d}", {"status": "Succeeded"})

    def _apply(self, p: dict, amount_minor: int, ok_status: str, waiting_status: str) -> dict:
        rule = self._rule(amount_minor)
        failed = rule["status"] == "Failed"
        final = "Failed" if failed else ok_status
        p["result_code"] = rule.get("resultCode") if failed else None
        if rule.get("callback", True):
            p["status"], p["pending"] = final, None
        else:  # ბანკმა „ვერ შეგვატყობინა": შუალედური სტატუსი, საბოლოო მხოლოდ GET status-ზე
            p["status"], p["pending"] = waiting_status, final
        return {"status": p["status"], "result_code": p["result_code"] if p["pending"] is None else None}

    def create(self, *, merchant_payment_id: str, total_minor: int, **_: object) -> dict:
        pay_id = f"mock_{uuid.uuid4().hex[:16]}"
        p = self.payments[pay_id] = {"authorized": total_minor, "captured": 0, "refunded": 0,
                                     "status": "Created", "pending": None, "result_code": None}
        res = self._apply(p, total_minor, "WaitingConfirm", "Processing")
        return {"pay_id": pay_id, **res, "approval_url": None}

    def _get(self, pay_id: str) -> dict:
        p = self.payments.get(pay_id)
        if p is None:
            raise ProviderError(f"unknown pay_id {pay_id}")
        return p

    def complete(self, pay_id: str, amount_minor: int) -> dict:
        p = self._get(pay_id)
        if p["status"] != "WaitingConfirm":
            raise ProviderError(f"cannot complete payment in status {p['status']}")
        if amount_minor > p["authorized"]:
            raise ProviderError("completion exceeds authorized hold")
        if self.forced:  # დემო: ბანკი ჩამოჭრას უარყოფს თანხის მიუხედავად
            rule, self.forced = self.forced, None
            p["status"], p["pending"], p["result_code"] = "Failed", None, rule.get("resultCode")
            return {"status": "Failed", "result_code": p["result_code"]}
        p["captured"] = amount_minor
        return self._apply(p, amount_minor, "Succeeded", "PaymentCompletionProcessing")

    def get_status(self, pay_id: str) -> dict:
        p = self._get(pay_id)
        if p["pending"]:
            p["status"], p["pending"] = p["pending"], None
        return {"status": p["status"], "result_code": p["result_code"]}

    def cancel(self, pay_id: str, amount_minor: int) -> dict:
        p = self._get(pay_id)
        if p["status"] == "WaitingConfirm" and not p["captured"]:  # ჩამოუჭრელი hold: TBC-ზეც cancel ათავისუფლებს
            p["authorized"], p["status"] = 0, "Returned"
            return {"status": p["status"], "result_code": None}
        if p["status"] not in ("Succeeded", "PartialReturned"):
            raise ProviderError("only captured payments can be refunded")
        if p["refunded"] + amount_minor > p["captured"]:
            raise ProviderError("refund exceeds captured amount")
        p["refunded"] += amount_minor
        p["status"] = "Returned" if p["refunded"] >= p["captured"] else "PartialReturned"
        return {"status": p["status"], "result_code": None}


class TbcSandboxProvider:
    """TBC Checkout (tpay) sandbox. მხოლოდ სატესტო გარემო — რეალური ფული აკრძალულია.

    ენდპოინტები: POST /v1/tpay/access-token, POST /v1/tpay/payments, GET /v1/tpay/payments/{payId},
    POST /v1/tpay/payments/{payId}/completion, POST /v1/tpay/payments/{payId}/cancel.
    შენიშვნა: ცოცხალ sandbox-ზე ჯერ შესამოწმებელია (ტესტები httpx.MockTransport-ით).
    """
    mode = "sandbox"

    def __init__(self, base_url: str, api_key: str, client_id: str, client_secret: str,
                 http: httpx.Client | None = None):
        if "test-api" not in base_url and not base_url.startswith("http://"):
            raise ValueError("TBC sandbox only: TBC_BASE_URL must point to the test API")
        if not (api_key and client_id and client_secret):
            raise ValueError("TBC_API_KEY, TBC_CLIENT_ID, TBC_CLIENT_SECRET are required for sandbox mode")
        self.api_key, self.client_id, self.client_secret = api_key, client_id, client_secret
        self.http = http or httpx.Client(base_url=base_url, timeout=10.0)
        self._token: tuple[str, float] | None = None

    def _auth(self) -> dict:
        if self._token is None or self._token[1] <= time.time() + 30:
            body = self._ok(self.http.post("/v1/tpay/access-token", headers={"apikey": self.api_key},
                                           data={"client_id": self.client_id, "client_secret": self.client_secret}))
            self._token = (body["access_token"], time.time() + float(body.get("expires_in", 3600)))
        return {"apikey": self.api_key, "Authorization": f"Bearer {self._token[0]}"}

    @staticmethod
    def _ok(r: httpx.Response) -> dict:
        if r.status_code >= 400:
            raise ProviderError(f"TBC {r.status_code}: {r.text[:200]}")
        try:
            return r.json() if r.content else {}
        except ValueError as exc:
            raise ProviderError("TBC returned non-JSON") from exc

    def _send(self, method: str, url: str, **kw) -> dict:
        try:
            return self._ok(self.http.request(method, url, headers=self._auth(), **kw))
        except httpx.HTTPError as exc:
            raise ProviderError(f"TBC unreachable ({type(exc).__name__})") from exc

    def create(self, *, merchant_payment_id: str, total_minor: int, subtotal_minor: int, shipping_minor: int,
               currency: str, return_url: str, callback_url: str, expiration_minutes: int) -> dict:
        body = {"amount": {"currency": currency, "total": gel_decimal(total_minor),
                           "subTotal": gel_decimal(subtotal_minor), "shipping": gel_decimal(shipping_minor)},
                "returnurl": return_url, "callbackUrl": callback_url, "preAuth": True,
                "merchantPaymentId": merchant_payment_id, "description": "Agent Guard order",
                "extra": f"AG {merchant_payment_id[:11]}", "language": "KA", "expirationMinutes": expiration_minutes}
        res = self._send("POST", "/v1/tpay/payments", json=body)
        approval = next((link.get("uri") for link in res.get("links") or [] if link.get("rel") == "approval_url"), None)
        return {"pay_id": res["payId"], "status": res.get("status", "Created"),
                "result_code": res.get("resultCode"), "approval_url": approval}

    def get_status(self, pay_id: str) -> dict:
        res = self._send("GET", f"/v1/tpay/payments/{pay_id}")
        return {"status": res.get("status"), "result_code": res.get("resultCode")}

    def complete(self, pay_id: str, amount_minor: int) -> dict:
        self._send("POST", f"/v1/tpay/payments/{pay_id}/completion", json={"amount": gel_decimal(amount_minor)})
        return self.get_status(pay_id)

    def cancel(self, pay_id: str, amount_minor: int) -> dict:
        self._send("POST", f"/v1/tpay/payments/{pay_id}/cancel", json={"amount": gel_decimal(amount_minor)})
        return self.get_status(pay_id)
