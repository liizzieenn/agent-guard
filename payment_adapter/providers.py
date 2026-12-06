"""გადახდის პროვაიდერები: Mock (ნაგულისხმევი), TBC Checkout sandbox, Flitt სატესტო მერჩანტი და Solana devnet.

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

import hashlib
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


FLITT_TEST_MERCHANT_ID = 1549901  # Flitt-ის საჯარო სატესტო მერჩანტი (docs.flitt.com/api/testing)
FLITT_TEST_SECRET = "test"
FLITT_BASE = "https://pay.flitt.com"


def flitt_signature(secret: str, params: dict) -> str:
    """Flitt: sha1(secret|მნიშვნელობები ანბანური რიგით), ცარიელი ველები გამოტოვებულია."""
    values = [str(params[k]) for k in sorted(params) if k != "signature" and params[k] not in ("", None)]
    return hashlib.sha1("|".join([secret, *values]).encode("utf-8")).hexdigest()


class FlittSandboxProvider:
    """Flitt (TBC-ის რეკომენდებული e-commerce) სატესტო მერჩანტზე. PAYMENT_MODE=flitt.

    მხოლოდ საჯარო სატესტო მერჩანტი 1549901 (secret "test"): სხვა merchant_id კოდშივე უარყოფილია,
    ამიტომ რეალური ფული ვერ ჩამოიჭრება. გასაღებები და რეგისტრაცია არ სჭირდება.

    preAuth ნაკადი TBC-ის სტატუსებზე აისახება (contracts/tbc_status_map.json უცვლელია):
      POST /api/checkout/url (preauth=Y) → checkout_url = approval_url, მომხმარებელი ბარათს Flitt-ის გვერდზე შეიყვანს
      approved + capture_status=hold → WaitingConfirm;  POST /api/capture/order_id → Succeeded
      POST /api/reverse/order_id: ჩამოუჭრელ hold-ზე ათავისუფლებს (reversed → Returned), ჩამოჭრილზე აბრუნებს
      declined, ან processing + response_code (ბარათი უარყოფილია) → Failed
    სატესტო ბარათები: 4444555511116666 (წარმატება), 4444111155556666 (უარი), ვადა/CVV ნებისმიერი.
    """
    mode = "flitt"
    callback_path = "/flitt/callback"

    def __init__(self, merchant_id: int = FLITT_TEST_MERCHANT_ID, secret: str = FLITT_TEST_SECRET,
                 http: httpx.Client | None = None, order_prefix: str = "ag"):
        if int(merchant_id) != FLITT_TEST_MERCHANT_ID:
            raise ValueError("Flitt sandbox only: merchant_id must be the public test merchant 1549901")
        self.merchant_id, self.secret, self.order_prefix = int(merchant_id), secret, order_prefix
        self.http = http or httpx.Client(base_url=FLITT_BASE, timeout=20.0)

    def _call(self, path: str, params: dict) -> dict:
        req = {**params, "merchant_id": self.merchant_id}
        req["signature"] = flitt_signature(self.secret, req)
        try:
            r = self.http.post(path, json={"request": req})
        except httpx.HTTPError as exc:
            raise ProviderError(f"Flitt unreachable ({type(exc).__name__})") from exc
        try:
            res = r.json().get("response") or {}
        except ValueError as exc:
            raise ProviderError("Flitt returned non-JSON") from exc
        if r.status_code >= 400 or res.get("response_status") != "success":
            raise ProviderError(f"Flitt {res.get('error_code', r.status_code)}: {res.get('error_message', r.text[:200])}")
        return res

    @staticmethod
    def _map(res: dict) -> dict:
        """Flitt-ის order status → TBC-ის „ნედლი" სტატუსი."""
        try:
            extra = json.loads(res.get("additional_info") or "{}")
        except ValueError:
            extra = {}
        order, code = res.get("order_status"), res.get("response_code")
        captured = round(float(extra.get("capture_amount") or 0) * 100)
        refunded = int(res.get("reversal_amount") or 0)
        if order == "declined" or (order == "processing" and code):
            return {"status": "Failed", "result_code": f"flitt_{code}" if code else "decline_generic"}
        if order == "expired":
            return {"status": "Expired", "result_code": None}
        if order == "reversed":
            return {"status": "Returned", "result_code": None}
        if order == "approved":
            if extra.get("capture_status") != "captured":
                return {"status": "WaitingConfirm", "result_code": None}
            if refunded >= captured > 0:
                return {"status": "Returned", "result_code": None}
            return {"status": "PartialReturned" if refunded else "Succeeded", "result_code": None}
        return {"status": "Processing" if order == "processing" else "Created", "result_code": None}

    def create(self, *, merchant_payment_id: str, total_minor: int, currency: str = "GEL", return_url: str = "",
               callback_url: str = "", expiration_minutes: int = 30, **_: object) -> dict:
        # სატესტო მერჩანტი საერთოა ყველასთვის, ამიტომ order_id უნიკალური სუფიქსით
        order_id = f"{self.order_prefix}-{merchant_payment_id}-{uuid.uuid4().hex[:8]}"
        res = self._call("/api/checkout/url", {
            "order_id": order_id, "order_desc": f"Agent Guard {merchant_payment_id}", "amount": int(total_minor),
            "currency": currency, "preauth": "Y", "lang": "ka", "lifetime": int(expiration_minutes) * 60,
            "response_url": return_url, "server_callback_url": callback_url})
        return {"pay_id": order_id, "status": "Created", "result_code": None, "approval_url": res.get("checkout_url")}

    def get_status(self, pay_id: str) -> dict:
        return self._map(self._call("/api/status/order_id", {"order_id": pay_id}))

    def complete(self, pay_id: str, amount_minor: int) -> dict:
        res = self._call("/api/capture/order_id", {"order_id": pay_id, "amount": int(amount_minor), "currency": "GEL"})
        if res.get("capture_status") not in ("captured", "hold") and res.get("response_code"):
            return {"status": "Failed", "result_code": f"flitt_{res['response_code']}"}
        return self.get_status(pay_id)

    def cancel(self, pay_id: str, amount_minor: int) -> dict:
        res = self._call("/api/reverse/order_id", {"order_id": pay_id, "amount": int(amount_minor), "currency": "GEL"})
        if res.get("reverse_status") == "declined":
            raise ProviderError(f"Flitt reverse declined: {res.get('response_description', '')}")
        return self.get_status(pay_id)


class SolanaDevnetProvider:
    """Solana devnet rail (PAYMENT_MODE=solana). მხოლოდ devnet და სატესტო თანხა, mainnet აკრძალულია.

    TBC-ის preAuth ნაკადი on-chain-ზე ასე აისახება (ინტერფეისი იგივეა, ამიტომ Mandate/Firewall უცვლელია):
      create   „ვირტუალური hold": payer საფულის ბალანსი უნდა ფარავდეს თანხას + უკვე დაბლოკილ hold-ებს
               (on-chain ოპერაცია არ არის). არ ჰყოფნის → Failed (decline_not_sufficient_funds).
      complete devnet გადარიცხვა payer → მაღაზიის რეგისტრირებული საფულე (common/merchants.py), იმავე
               ტრანზაქციაში SPL Memo: agentguard:v1:pay:<payment_mandate_id>:<cart_hash>. მიმღებს ვიღებთ
               მხოლოდ რეესტრიდან და არა აგენტისგან ან მაღაზიის quote-იდან.
      cancel   ჩამოუჭრელი hold → უბრალოდ თავისუფლდება. ჩამოჭრილი → refund: devnet გადარიცხვა მაღაზიიდან
               payer-ზე, memo მიუთითებს თავდაპირველ tx-ს (დემოში მაღაზიის გასაღები ჩვენთანაა: custodial).
    სტატუსები TBC-ის სახელებით ბრუნდება, რომ contracts/tbc_status_map.json იგივე დარჩეს.
    """
    mode = "solana"

    def __init__(self, rpc=None, *, payer=None, merchant_key=None, wallet_of=None, confirm_timeout: float = 30.0):
        from common import solana as sol
        from common.merchants import solana_wallet
        self.sol = sol
        self.rpc = rpc or sol.SolanaRpc()
        self.payer = payer or sol.load_keypair("payer")
        if self.payer is None:
            raise ValueError("Solana payer key missing: run python -m payment_adapter.solana_setup")
        self.merchant_key = merchant_key or sol.load_keypair
        self.wallet_of = wallet_of or solana_wallet
        self.confirm_timeout = confirm_timeout
        self.payments: dict[str, dict] = {}

    # ---- დამხმარეები ----
    def _get(self, pay_id: str) -> dict:
        p = self.payments.get(pay_id)
        if p is None:
            raise ProviderError(f"unknown pay_id {pay_id}")
        return p

    def _rpc(self, fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except self.sol.SolanaError as exc:
            raise ProviderError(f"Solana: {exc}") from exc

    def chain_info(self, pay_id: str) -> dict:
        """on-chain მტკიცებულება adapter-ისთვის: signature, explorer ბმული, მიმღები, refund-ები."""
        p = self.payments.get(pay_id) or {}
        info = {"network": "solana-devnet", "payer": str(self.payer.pubkey()), "payee": p.get("payee_wallet"),
                "lamports": p.get("captured_lamports") or None, "signature": p.get("signature"),
                "explorer_url": self.sol.explorer_tx(p["signature"]) if p.get("signature") else None,
                "memo": p.get("memo"), "refunds": p.get("refunds") or []}
        return {k: v for k, v in info.items() if v not in (None, [])}

    def prepare_capture(self, pay_id: str, *, merchant_id: str, memo: str) -> None:
        """adapter გადასცემს ჩამოჭრამდე: ვის ეკუთვნის თანხა (რეესტრის id) და memo."""
        p = self._get(pay_id)
        p["merchant_id"], p["memo"] = merchant_id, memo

    # ---- Provider ინტერფეისი ----
    def create(self, *, merchant_payment_id: str, total_minor: int, **_: object) -> dict:
        lamports = self.sol.minor_to_lamports(total_minor)
        balance = self._rpc(self.rpc.balance, str(self.payer.pubkey()))
        reserved = sum(x["authorized_lamports"] for x in self.payments.values()
                       if x["status"] == "WaitingConfirm" and not x["captured"])
        pay_id = f"sol_{uuid.uuid4().hex[:16]}"
        ok = balance - reserved >= lamports + self.sol.FEE_RESERVE_LAMPORTS
        self.payments[pay_id] = {"ref": merchant_payment_id, "authorized": total_minor,
                                 "authorized_lamports": lamports, "captured": 0, "captured_lamports": 0,
                                 "refunded": 0, "status": "WaitingConfirm" if ok else "Failed",
                                 "result_code": None if ok else "decline_not_sufficient_funds",
                                 "signature": None, "refunds": []}
        p = self.payments[pay_id]
        return {"pay_id": pay_id, "status": p["status"], "result_code": p["result_code"], "approval_url": None}

    def complete(self, pay_id: str, amount_minor: int) -> dict:
        p = self._get(pay_id)
        if p["status"] != "WaitingConfirm":
            raise ProviderError(f"cannot complete payment in status {p['status']}")
        if amount_minor > p["authorized"]:
            raise ProviderError("completion exceeds authorized hold")
        merchant_id = p.get("merchant_id")
        to = self.wallet_of(merchant_id) if merchant_id else None
        if not to:  # მიმღები მხოლოდ რეესტრიდან; უცნობ საფულეზე ფულს არ ვგზავნით
            raise ProviderError(f"PAYEE_UNKNOWN: no registered devnet wallet for {merchant_id}")
        lamports = self.sol.minor_to_lamports(amount_minor)
        sig = self._rpc(self.rpc.send, self.payer, to=to, lamports=lamports,
                        memo=p.get("memo") or f"agentguard:v1:pay:{p['ref']}")
        p.update(signature=sig, payee_wallet=to, captured=amount_minor, captured_lamports=lamports,
                 status="PaymentCompletionProcessing")
        return self._poll(p, self.confirm_timeout)

    def _poll(self, p: dict, timeout: float) -> dict:
        if p["status"] == "PaymentCompletionProcessing":
            s = self._rpc(self.rpc.wait, p["signature"], timeout) if timeout else self._rpc(self.rpc.status,
                                                                                          p["signature"])
            if s == "confirmed":
                p["status"] = "Succeeded"
            elif s == "failed":
                p.update(status="Failed", result_code="decline_chain_error", captured=0, captured_lamports=0)
        return {"status": p["status"], "result_code": p["result_code"]}

    def get_status(self, pay_id: str) -> dict:
        return self._poll(self._get(pay_id), 0)

    def cancel(self, pay_id: str, amount_minor: int) -> dict:
        p = self._get(pay_id)
        if p["status"] == "WaitingConfirm" and not p["captured"]:  # ვირტუალური hold თავისუფლდება
            p["authorized"], p["authorized_lamports"], p["status"] = 0, 0, "Returned"
            return {"status": "Returned", "result_code": None}
        if p["status"] not in ("Succeeded", "PartialReturned"):
            raise ProviderError("only captured payments can be refunded")
        if p["refunded"] + amount_minor > p["captured"]:
            raise ProviderError("refund exceeds captured amount")
        merchant = self.merchant_key(p["merchant_id"])
        if merchant is None or str(merchant.pubkey()) != p["payee_wallet"]:
            raise ProviderError("merchant devnet key not available for refund")
        lamports = self.sol.minor_to_lamports(amount_minor)
        sig = self._rpc(self.rpc.send, merchant, to=str(self.payer.pubkey()), lamports=lamports,
                        memo=f"agentguard:v1:refund:{p['ref']}:{p['signature']}")
        if self._rpc(self.rpc.wait, sig, self.confirm_timeout) != "confirmed":
            raise ProviderError(f"refund tx not confirmed: {sig}")
        p["refunded"] += amount_minor
        p["refunds"].append({"signature": sig, "explorer_url": self.sol.explorer_tx(sig), "amount_minor": amount_minor})
        p["status"] = "Returned" if p["refunded"] >= p["captured"] else "PartialReturned"
        return {"status": p["status"], "result_code": None}
