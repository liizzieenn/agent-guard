"""Payment adapter v0.2 (პორტი 8003). TBC_MODE=mock (ნაგულისხმევი) | sandbox; PAYMENT_MODE=solana (devnet).
რეალური ფული და mainnet აკრძალულია.

გაშვება: uvicorn payment_adapter.api:app --port 8003

ნაკადი (PREAUTH_MODE=intent, ნაგულისხმევი):
  POST /holds {intent_id}     intent-ის დასტურის შემდეგ: ბანკში hold მაქსიმალურ თანხაზე (preAuth)
                              → Mandate: funding held | failed. sandbox-ში მომხმარებელი ადასტურებს approval_url-ზე.
  POST /payments {cart_id}    Firewall /decide → allow: Mandate /mandates/payments (Mandate თვითონ ამოწმებს
                              Firewall-ის ხელმოწერილ, ერთჯერად allow-ს) → hold-იდან ჩამოჭრა კალათის თანხით.
                              ask_human: requires_human, ელოდება /resume-ს. block / Firewall მიუწვდომელია → blocked.
  POST /payments/{id}/resume {decision_id}   Firewall /verify (based_on, subject) → ჩამოჭრა ან rejected_by_human
PREAUTH_MODE=cart: hold არ არის; გადახდისას იქმნება preAuth კალათის თანხაზე და დასტურის შემდეგ იჭრება.
გადახდა კურიერთან (intent.funding.mode = on_delivery): ბანკი არ მონაწილეობს. Firewall-ის allow-ით იქმნება Payment
მანდატი და შეკვეთა სტატუსით pay_on_delivery (თანხას კურიერი იღებს).
ნამდვილი მაღაზია (common/merchants.py checkout="merchant", „ყველაფერი"): allow-ის შემდეგ შეკვეთა მაღაზიაში
ფორმდება მომხმარებლის ანგარიშით და ბარათს მაღაზიის ბანკი ჭრის (store_checkout.py). /payments-ის checkout ველი
({account, card}) მხოლოდ მეხსიერებაშია: პასუხში, ლოგსა და აუდიტში არ ჩანს და გადახდის შემდეგ იშლება.

GET /payments/{id}, GET /holds/{intent_id}   სტატუსი (არასაბოლოოზე პროვაიდერს ეკითხება)
POST /holds/{intent_id}/release   გაუქმებული მიზანი (მაგ. მისამართის შეცვლა): დაბლოკილი თანხა თავისუფლდება
POST /tbc/callback            body-ს არ ვენდობით: მხოლოდ PaymentId → GET status პროვაიდერთან
POST /refunds                 Firewall decide(action=refund) + /verify → პროვაიდერის cancel
GET /pay/return               TBC-დან დაბრუნების გვერდი

შედეგები: Mandate-ს (/outcome), Firewall-ს (ხელმოწერილი /firewall/payment-events) და Audit-ს.
"""
from __future__ import annotations

import sys
import threading
from typing import Callable

import httpx
from fastapi import BackgroundTasks, FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict

from common import config
from common.auth import bearer
from common.clock import Clock, iso, utcnow
from common.crypto import hmac_sign
from common.errors import ServiceError, install_error_handler
from common.http import HttpClient
from common.ids import new_id
from common.merchants import MERCHANTS, merchant_checkout, site_url, solana_wallet

from .providers import STATUS_MAP, MockProvider, Provider, ProviderError, SolanaDevnetProvider, TbcSandboxProvider
from .store_checkout import CheckoutError, StoreCheckout, last4

AuditSink = Callable[[dict], None]
FINAL = {"blocked", "rejected_by_human", "captured", "pay_on_delivery", "declined", "expired", "refunded", "cancelled",
         "partially_refunded"}
DECLINES_KA = {
    "decline_not_sufficient_funds": ("ბარათზე საკმარისი თანხა არ არის.",
                                     "სცადეთ სხვა ბარათი ან ავირჩიო უფრო იაფი ვარიანტი?"),
    "decline_suspected_fraud": ("ბანკმა გადახდა საეჭვოდ მიიჩნია და შეაჩერა.", "დაუკავშირდით თქვენს ბანკს."),
    "decline_chain_error": ("Solana devnet-მა ტრანზაქცია უარყო.", "სცადეთ თავიდან ცოტა ხანში."),
}


def _decline(code: str | None) -> dict:
    msg, hint = DECLINES_KA.get(code or "", ("ბანკმა გადახდა უარყო.", "სცადეთ სხვა ბარათი."))
    return {"code": code or "decline_generic", "message_ka": msg, "retry_allowed": False, "suggestion_ka": hint}


STORE_ORDER_STATUS_KA = {
    "awaiting_payment": "გადახდის მოლოდინში", "new": "მიღებულია, მუშავდება", "confirmed": "დადასტურებულია",
    "delivering": "გზაშია", "delivered": "მიტანილია", "cancelled": "გაუქმებულია",
}
STORE_REFUND_STATUS_KA = {"requested": "განხილვაშია", "processing": "მუშავდება", "refunded": "დაბრუნებულია",
                          "rejected": "უარყოფილია"}


def store_order_view(o: dict) -> dict:
    """მაღაზიის შეკვეთა აგენტისთვის და UI-სთვის: მხოლოდ სტატუსი, თანხები და დაბრუნების მოთხოვნები."""
    refunds = o.get("refund_requests") or []
    return {"number": str(o["number"]), "status": o["status"],
            "status_ka": STORE_ORDER_STATUS_KA.get(o["status"], o["status"]),
            "payment_status": o["payment_status"], "total_minor": o["total_minor"],
            "refunded_minor": o.get("refunded_minor", 0), "delivered_at": o.get("delivered_at"),
            "refund_request": ({"status": refunds[0]["status"],
                                "status_ka": STORE_REFUND_STATUS_KA.get(refunds[0]["status"], refunds[0]["status"]),
                                "amount_minor": refunds[0]["amount_minor"], "store_note": refunds[0].get("admin_note")}
                               if refunds else None)}


def default_provider() -> Provider:
    mode = config.env("PAYMENT_MODE", "").strip() or config.env("TBC_MODE", "mock")
    if mode == "solana":
        try:
            return SolanaDevnetProvider()
        except (ValueError, ImportError) as exc:
            print(f"[payment_adapter] PAYMENT_MODE=solana ვერ ჩაირთო ({exc}). ვიყენებ mock-ს. "
                  "გაუშვი: python -m payment_adapter.solana_setup", file=sys.stderr)
            return MockProvider()
    if mode == "mock":
        return MockProvider()
    if mode == "sandbox":
        try:
            return TbcSandboxProvider(config.env("TBC_BASE_URL", "https://test-api.tbcbank.ge").strip().rstrip("/"),
                                      config.env("TBC_API_KEY", "").strip(), config.env("TBC_CLIENT_ID", "").strip(),
                                      config.env("TBC_CLIENT_SECRET", "").strip())
        except ValueError as exc:  # არასრული/არასწორი კონფიგი: დემო არ ჩერდება, mock-ზე გადავდივართ
            print(f"[payment_adapter] TBC_MODE=sandbox ვერ ჩაირთო ({exc}). ვიყენებ mock-ს. "
                  "შეამოწმე: python -m payment_adapter.tbc_check", file=sys.stderr)
            return MockProvider()
    raise RuntimeError(f"TBC_MODE must be mock or sandbox (or PAYMENT_MODE=solana), got {mode!r}")


def http_audit(base_url: str, timeout: float = 1.0) -> AuditSink:
    def send(event: dict) -> None:
        try:
            httpx.post(f"{base_url}/audit/events", json=event, timeout=timeout)
        except Exception:  # noqa: BLE001 — audit-ის გათიშვა გადახდას არ აჩერებს
            pass
    return send


class HoldRequest(BaseModel):
    intent_id: str


class PayRequest(BaseModel):
    cart_id: str
    checkout: dict | None = None  # ნამდვილი მაღაზიისთვის: {"account": სესია, "card": {...}}; მხოლოდ მეხსიერებაში


class StoreOrderRequest(BaseModel):
    checkout: dict  # {"account": მაღაზიის სესია}; მხოლოდ მეხსიერებაში


class ResumeRequest(BaseModel):
    decision_id: str


class RefundRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    payment_id: str
    amount: dict
    order_id: str | None = None
    reason_code: str | None = None
    refund_request_id: str | None = None
    checkout: dict | None = None  # ნამდვილი მაღაზია: {"account": სესია}; მხოლოდ მეხსიერებაში, Firewall-ს არ ეგზავნება


REFUND_REASONS_KA = {
    "size_mismatch": "ზომა არ მოერგო", "late_delivery": "მიტანა დაგვიანდა", "damaged": "ნივთი დაზიანებულია",
    "not_as_described": "ნივთი აღწერას არ შეესაბამება", "changed_mind": "გადავიფიქრე",
}


class CallbackBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    PaymentId: str


def create_app(mandate: HttpClient | None = None, firewall: HttpClient | None = None, *,
               service_token: str | None = None, provider: Provider | None = None, audit: AuditSink | None = None,
               clock: Clock = utcnow, keys: tuple[str, bytes] | None = None,
               public_url: str | None = None, stores: dict[str, HttpClient] | None = None) -> FastAPI:
    mandate = mandate or httpx.Client(base_url=config.env("MANDATE_URL", "http://127.0.0.1:8001"), timeout=5.0)
    firewall = firewall or httpx.Client(base_url=config.env("FIREWALL_URL", "http://127.0.0.1:8002"), timeout=5.0)
    svc_headers = bearer(service_token or config.service_token())
    prov = provider or default_provider()
    emit = audit or http_audit(config.env("AUDIT_URL", "http://127.0.0.1:8004"))
    kid, key = keys or config.adapter_keys()
    base = (public_url or config.env("PUBLIC_URL", "http://127.0.0.1:8003")).rstrip("/")
    if stores is None:
        stores = {m: httpx.Client(base_url=site_url(m), timeout=10.0) for m in MERCHANTS
                  if merchant_checkout(m) == "merchant"}

    app = FastAPI(title="Agent Guard — Payment adapter", version="0.2.0")
    install_error_handler(app)
    lock = threading.RLock()
    payments: dict[str, dict] = {}   # payment_id → ჩანაწერი
    by_cart: dict[str, str] = {}     # cart_id → payment_id
    holds: dict[str, dict] = {}      # intent_id → hold
    by_pay_id: dict[str, tuple[str, str]] = {}  # TBC pay_id → ("hold", intent_id) | ("payment", payment_id)
    app.state.payments, app.state.holds = payments, holds

    # ---------------- დამხმარეები ----------------

    def call(client: HttpClient, method: str, url: str, what: str = "UPSTREAM", **kw) -> dict:
        try:
            r = client.request(method, url, **kw)
        except httpx.HTTPError as exc:
            raise ServiceError(f"{what}_UNAVAILABLE", "სერვისი მიუწვდომელია, გადახდა არ შესრულდა",
                               f"{what} unreachable ({type(exc).__name__})", status=503) from None
        try:
            body = r.json()
        except ValueError:
            raise ServiceError(f"{what}_UNAVAILABLE", "სერვისმა უცნაური პასუხი დააბრუნა", f"{what}: non-JSON",
                               status=503) from None
        if r.status_code >= 400:
            err = body.get("error", {}) if isinstance(body, dict) else {}
            raise ServiceError(err.get("code", "UPSTREAM_ERROR"), err.get("message_ka", "შეცდომა"),
                               err.get("message_en", str(body)), status=r.status_code)
        return body

    def public(p: dict) -> dict:
        pay_id = (p.get("provider") or {}).get("pay_id")
        if pay_id and hasattr(prov, "chain_info"):  # Solana: on-chain მტკიცებულება (signature, explorer)
            p["provider"]["chain"] = prov.chain_info(pay_id)
        return {k: v for k, v in p.items() if not k.startswith("_")}

    def prepare_capture(pay_id: str, pm: dict) -> None:
        """Solana: მიმღები = რეესტრის საფულე payee.merchant_id-ით; memo აკავშირებს tx-ს Payment მანდატთან."""
        if hasattr(prov, "prepare_capture"):
            prov.prepare_capture(pay_id, merchant_id=pm["payee"]["merchant_id"],
                                 memo=f"agentguard:v1:pay:{pm['id']}:{pm['cart_hash']}")

    def tx_note(p: dict) -> str:
        sig = (p.get("provider") or {}).get("pay_id") and hasattr(prov, "chain_info") \
            and prov.chain_info(p["provider"]["pay_id"]).get("signature")
        return f" · devnet tx {sig}" if sig else ""

    def later(bg: BackgroundTasks | None, fn: Callable, *args) -> None:
        if bg is not None:
            bg.add_task(fn, *args)
        else:
            fn(*args)

    def audit_event(bg: BackgroundTasks | None, event: str, p: dict, summary_ka: str) -> None:
        refs = {k: p.get(k) for k in ("cart_id", "payment_mandate_id", "payment_id", "order_id")}
        refs["intent_id"] = p.get("_intent_id")
        refs["decision_id"] = (p.get("decision") or {}).get("decision_id")
        later(bg, emit, {"trace_id": p.get("_trace_id"), "actor": "payment_adapter", "event": event,
                         "refs": {k: v for k, v in refs.items() if v}, "summary_ka": summary_ka})

    def notify_firewall(event: str, p: dict, amount: dict) -> None:
        """ხელმოწერილი მოვლენა Firewall-ს (DUPLICATE / RETRY_AFTER_DECLINE / REFUND წესებისთვის)."""
        ev = {"event": event, "payment_id": p["payment_id"], "payment_mandate_id": p.get("payment_mandate_id"),
              "order_id": p.get("order_id"), "amount": amount, "at": iso(clock()), "cart_id": p.get("cart_id"),
              "intent_id": p.get("_intent_id")}
        ev = {k: v for k, v in ev.items() if v is not None}
        ev["signature"] = hmac_sign(ev, key, kid)
        for _ in range(2):  # ერთი განმეორება; Mandate service-იც კრძალავს დუბლიკატს
            try:
                if firewall.post("/firewall/payment-events", json=ev).status_code < 500:
                    return
            except httpx.HTTPError:
                pass

    def outcome(p: dict, status: str) -> None:
        try:
            call(mandate, "POST", f"/mandates/payments/{p['payment_mandate_id']}/outcome", "MANDATE",
                 headers=svc_headers, json={"status": status})
        except ServiceError:
            p["_outcome_pending"] = status  # შემდეგ refresh-ზე ვცდით თავიდან

    # ---------------- hold (PREAUTH_MODE=intent) ----------------

    def hold_view(h: dict) -> dict:
        return {k: h[k] for k in ("hold_id", "intent_id", "status", "amount", "approval_url", "mode", "decline")}

    def apply_hold(h: dict, tbc_status: str | None, result_code: str | None) -> None:
        mapped = STATUS_MAP.get(tbc_status or "", "processing")
        new = {"authorized": "held", "declined": "failed", "expired": "failed"}.get(mapped, "pending_customer")
        if new == h["status"]:
            return
        h["status"] = new
        if new == "failed":
            h["decline"] = _decline(result_code)
        if new in ("held", "failed"):
            try:
                call(mandate, "POST", f"/mandates/intents/{h['intent_id']}/funding", "MANDATE", headers=svc_headers,
                     json={"status": new, "hold_id": h["hold_id"]})
            except ServiceError:
                h["status"] = "pending_customer"  # Mandate-მა ვერ მიიღო — შემდეგ refresh-ზე თავიდან

    def refresh_hold(h: dict) -> None:
        if h["status"] in ("held", "failed"):
            return
        try:
            s = prov.get_status(h["_pay_id"])
        except ProviderError:
            return
        with lock:
            apply_hold(h, s["status"], s.get("result_code"))

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "payment_adapter", "tbc_mode": prov.mode, "preauth_mode": config.preauth_mode()}

    @app.post("/holds", status_code=201)
    def create_hold(req: HoldRequest) -> dict:
        with lock:
            if req.intent_id in holds:  # Idempotency: intent_id
                refresh_hold(holds[req.intent_id])
                return hold_view(holds[req.intent_id])
        intent = call(mandate, "GET", f"/mandates/{req.intent_id}", "MANDATE")
        v = call(mandate, "POST", "/mandates/verify", "MANDATE", json={"mandate": intent})
        if not v["valid"] or v["status"] != "awaiting_funds":
            raise ServiceError("INTENT_NOT_FUNDABLE", "ეს მიზანი დაფინანსებისთვის მზად არ არის",
                               f"intent valid={v['valid']} status={v['status']}", status=409)
        amount = intent["funding"]["hold_amount"]
        hold_id = new_id("hd")
        try:
            res = prov.create(merchant_payment_id=hold_id, total_minor=amount["amount_minor"],
                              subtotal_minor=amount["amount_minor"], shipping_minor=0, currency=amount["currency"],
                              return_url=f"{base}/pay/return?hold_id={hold_id}", callback_url=f"{base}/tbc/callback",
                              expiration_minutes=30)
        except ProviderError as exc:
            raise ServiceError("PROVIDER_UNAVAILABLE", "ბანკთან კავშირი ვერ დამყარდა", str(exc), status=503) from None
        h = {"hold_id": hold_id, "intent_id": req.intent_id, "status": "pending_customer", "amount": amount,
             "approval_url": res.get("approval_url"), "mode": prov.mode, "decline": None, "_pay_id": res["pay_id"]}
        with lock:
            holds[req.intent_id] = h
            by_pay_id[res["pay_id"]] = ("hold", req.intent_id)
            apply_hold(h, res["status"], res.get("result_code"))
        return hold_view(h)

    @app.get("/holds/{intent_id}")
    def get_hold(intent_id: str) -> dict:
        h = holds.get(intent_id)
        if h is None:
            raise ServiceError("NOT_FOUND", "hold ვერ მოიძებნა", "hold not found", status=404)
        refresh_hold(h)
        return hold_view(h)

    @app.post("/holds/{intent_id}/release")
    def release_hold(intent_id: str) -> dict:
        """გაუქმებული მიზანი (მაგ. მისამართის შეცვლა): დაბლოკილი თანხა ბანკში თავისუფლდება."""
        h = holds.get(intent_id)
        if h is None:
            raise ServiceError("HOLD_NOT_FOUND", "დაბლოკილი თანხა ვერ მოიძებნა", f"no hold for {intent_id}", status=404)
        with lock:
            if h["status"] == "held":
                try:
                    prov.cancel(h["_pay_id"], h["amount"]["amount_minor"])
                except ProviderError as exc:
                    raise ServiceError("PROVIDER_UNAVAILABLE", "ბანკმა თანხა ვერ გაათავისუფლა", str(exc),
                                       status=503) from None
            h["status"] = "released"
        return hold_view(h)

    # ---------------- გადახდა ----------------

    def apply_payment(p: dict, tbc_status: str | None, result_code: str | None, bg: BackgroundTasks | None) -> None:
        """პროვაიდერის სტატუსი → ჩანაწერი. authorized (cart რეჟიმი) → ვჭრით; captured/declined → შეტყობინებები."""
        mapped = STATUS_MAP.get(tbc_status or "", "processing")
        if mapped == "authorized" and p["status"] == "pending_customer":  # PREAUTH_MODE=cart: დაადასტურა
            p["status"] = "capturing"
            try:
                s = prov.complete(p["provider"]["pay_id"], p["amount"]["amount_minor"])
            except ProviderError:
                return
            mapped, result_code = STATUS_MAP.get(s["status"] or "", "processing"), s.get("result_code")
        if mapped == "captured" and p["status"] != "captured":
            p.update(status="captured", order_id=p.get("order_id") or new_id("ord"))
            outcome(p, "captured")
            later(bg, notify_firewall, "payment.captured", p, p["amount"])
            audit_event(bg, "payment.captured", p, f"გადახდა შესრულდა: {p['amount']['amount_minor'] / 100:g}₾{tx_note(p)}")
        elif mapped in ("declined", "expired") and p["status"] not in ("declined", "expired"):
            p.update(status=mapped, decline=_decline(result_code))
            outcome(p, "failed" if mapped == "declined" else "expired")
            later(bg, notify_firewall, "payment.declined", p, p["amount"])
            audit_event(bg, f"payment.{mapped}", p, f"ბანკმა გადახდა უარყო ({p['decline']['code']})")
        elif mapped in ("refunded", "partially_refunded"):
            p["status"] = mapped
        elif mapped == "capturing":
            p["status"] = "capturing"

    def refresh_payment(p: dict, bg: BackgroundTasks | None) -> None:
        if p.get("_outcome_pending"):
            outcome(p, p.pop("_outcome_pending"))
        if p["status"] in FINAL or not p["provider"].get("pay_id"):
            return
        try:
            s = prov.get_status(p["provider"]["pay_id"])
        except ProviderError:
            return
        with lock:
            apply_payment(p, s["status"], s.get("result_code"), bg)

    def store_pay_solana(p: dict, pm: dict, checkout: StoreCheckout, account: str, order) -> object:
        """ნამდვილი მაღაზია Solana devnet-ით: მიმღები მხოლოდ რეესტრის საფულე, თანხა ჩვენი კურსით, memo აკავშირებს
        tx-ს მაღაზიის შეკვეთასთან და Payment მანდატთან. მაღაზია tx-ს ქსელში თვითონ ამოწმებს."""
        sol = order.solana or {}
        registry = solana_wallet(pm["payee"]["merchant_id"])

        def fail(code: str, message_ka: str):
            checkout.cancel(account, order)
            raise CheckoutError(code, message_ka)

        if not sol:
            fail("STORE_SOLANA_UNAVAILABLE", "მაღაზიაში Solana-თი გადახდა ჩართული არ არის.")
        if not registry:
            fail("PAYEE_UNREGISTERED", "მაღაზიის Solana საფულე რეესტრში არ არის (.env: SOLANA_WALLET_STORE_MAIN). "
                                       "ფულს უცნობ მისამართზე არ ვგზავნით.")
        if sol.get("wallet") != registry:
            fail("PAYEE_MISMATCH", f"მაღაზიამ სხვა საფულე მოითხოვა ({str(sol.get('wallet'))[:8]}…), რეესტრში "
                                   f"{registry[:8]}… წერია. ფულს არ ვგზავნით.")
        lamports = prov.sol.minor_to_lamports(order.total_minor)
        if sol.get("lamports") != lamports:
            fail("STORE_TOTAL_MISMATCH", f"მაღაზიამ {sol.get('lamports')} lamports მოითხოვა, ჩვენი კურსით "
                                         f"{lamports} გამოდის. ფულს არ ვგზავნით.")
        memo = f"{sol['memo']} agentguard:v1:pay:{pm['id']}"
        try:
            sig = prov.rpc.send(prov.payer, to=registry, lamports=lamports, memo=memo)
            status = prov.rpc.wait(sig, prov.confirm_timeout)
        except (prov.sol.SolanaError, ValueError) as exc:
            fail("CHAIN_ERROR", f"Solana devnet: {exc}")
        if status == "failed":
            fail("CHAIN_ERROR", "Solana devnet-მა ტრანზაქცია უარყო (payer-ის ბალანსი ხომ არ აკლია?).")
        p["provider"]["chain"] = {"network": "solana-devnet", "payer": str(prov.payer.pubkey()), "payee": registry,
                                  "lamports": lamports, "signature": sig, "memo": memo,
                                  "explorer_url": prov.sol.explorer_tx(sig), "refunds": []}
        if status != "confirmed":  # ჯერ არ დადასტურდა: შეკვეთას არ ვაუქმებთ, ფული შეიძლება ჯერ მივიდეს
            raise CheckoutError("CHAIN_PENDING", "ტრანზაქცია ჯერ არ დადასტურდა. შეკვეთა მაღაზიაში გადახდის "
                                                 "მოლოდინშია; tx ბმული ქვითარშია.")
        return checkout.confirm_solana(account, order, sig)

    def store_capture(p: dict, pm: dict, bg: BackgroundTasks) -> dict:
        """ნამდვილი მაღაზია: შეკვეთა მომხმარებლის ანგარიშით, ბარათით (მაღაზიის ბანკი) ან კურიერთან."""
        secret = p.pop("_checkout", None) or {}  # ერთჯერადი: მეორე ცდაზე მომხმარებელი ბარათს თავიდან შეიყვანს
        mid, cash = pm["payee"]["merchant_id"], pm["funding"]["mode"] == "on_delivery"
        hold_id = pm["funding"].get("hold_id")
        p["provider"] = {"mode": "merchant", "pay_id": None, "hold_id": hold_id, "merchant_id": mid}
        checkout = StoreCheckout(stores[mid])
        order = None
        try:
            if not secret.get("account"):
                raise CheckoutError("STORE_ACCOUNT_MISSING", "მაღაზიის ანგარიში დაკავშირებული არ არის.")
            intent = call(mandate, "GET", f"/mandates/{pm['intent_id']}", "MANDATE")
            rail_solana = prov.mode == "solana"  # PAYMENT_MODE=solana: მაღაზიაშიც devnet-ით ვიხდით, ბარათი არ სჭირდება
            method = "cash" if cash else ("solana" if rail_solana else "card")
            order = checkout.place_order(secret["account"], p["_cart"], intent["ship_to"], method)
            p["provider"]["store_order_id"] = order.order_id
            if order.total_minor > pm["amount"]["amount_minor"]:  # მაღაზია მეტს ითხოვს, ვიდრე ხელმოწერილია
                checkout.cancel(secret["account"], order)
                raise CheckoutError("STORE_TOTAL_MISMATCH", f"მაღაზიამ {order.total_minor / 100:g}₾ მოითხოვა, "
                                    f"დადასტურებულია {pm['amount']['amount_minor'] / 100:g}₾. შეკვეთა გაუქმდა.")
            if method == "solana":
                order = store_pay_solana(p, pm, checkout, secret["account"], order)
            elif not cash:
                if not secret.get("card"):
                    checkout.cancel(secret["account"], order)
                    raise CheckoutError("CARD_MISSING", "ბარათის მონაცემები არ მოგვცეს.")
                p["card_last4"] = last4(secret["card"])
                order = checkout.pay_card(secret["account"], order, secret["card"])
        except CheckoutError as exc:
            p.update(status="declined", decline={"code": exc.code, "message_ka": exc.message_ka,
                                                 "retry_allowed": exc.code in ("CARD_INVALID", "STORE_UNAVAILABLE"),
                                                 "suggestion_ka": "შეამოწმეთ და სცადეთ ხელახლა."})
            outcome(p, "failed")
            audit_event(bg, "payment.declined", p, f"მაღაზია: {exc.code}")
            return public(p)
        p["order_id"] = f"№{order.number}"
        if cash:
            p["status"] = "pay_on_delivery"
            outcome(p, "pay_on_delivery")
            audit_event(bg, "payment.on_delivery", p, f"შეკვეთა მაღაზიაში, გადახდა კურიერთან: {order.total_minor / 100:g}₾")
            return public(p)
        if order.payment_status != "paid":
            checkout.cancel(secret["account"], order)
            p.update(status="declined", decline={**_decline(None), "message_ka": "ბანკმა ბარათი უარყო."})
            outcome(p, "failed")
            later(bg, notify_firewall, "payment.declined", p, p["amount"])
            audit_event(bg, "payment.declined", p, "მაღაზიის ბანკმა ბარათი უარყო")
            return public(p)
        p["status"] = "captured"
        outcome(p, "captured")
        h = holds.get(p["_intent_id"])
        if h is not None and h["status"] == "held":  # შერეული მიზანი: ჩვენი hold აღარ სჭირდება
            try:
                prov.cancel(h["_pay_id"], h["amount"]["amount_minor"])
                h["status"] = "released"
            except ProviderError:
                pass
        later(bg, notify_firewall, "payment.captured", p, p["amount"])
        sig = ((p["provider"].get("chain") or {}).get("signature"))
        audit_event(bg, "payment.captured", p, f"მაღაზიაში გადახდილია: {order.total_minor / 100:g}₾"
                                               + (f" · devnet tx {sig}" if sig else ""))
        return public(p)

    def capture(p: dict, decision: dict, bg: BackgroundTasks) -> dict:
        try:  # Mandate service ამოწმებს Firewall-ის ხელმოწერილ, ერთჯერად allow-ს და subject-ს
            pm = call(mandate, "POST", "/mandates/payments", "MANDATE", headers=svc_headers,
                      json={"cart_id": p["cart_id"], "decision_id": decision["decision_id"]})
        except ServiceError as exc:  # უარი → არ ვიხდით
            p.update(status="blocked", decision={"decision_id": decision["decision_id"], "verdict": "block",
                                                 "explanation_ka": exc.message_ka, "code": exc.code})
            return public(p)
        p.update(payment_mandate_id=pm["id"], amount=pm["amount"],
                 decision={"decision_id": decision["decision_id"], "verdict": "allow",
                           "explanation_ka": decision.get("explanation_ka") or "გადახდა დაშვებულია."})
        if merchant_checkout(pm["payee"]["merchant_id"]) == "merchant":
            return store_capture(p, pm, bg)
        if (pm.get("funding") or {}).get("mode") == "on_delivery":  # კურიერთან: ბანკი არ მონაწილეობს
            p.update(status="pay_on_delivery", order_id=new_id("ord"),
                     decision={**p["decision"], "explanation_ka": decision.get("explanation_ka") or "შეკვეთა დაშვებულია."},
                     provider={"mode": "on_delivery", "pay_id": None, "hold_id": None})
            outcome(p, "pay_on_delivery")
            audit_event(bg, "payment.on_delivery", p, f"შეკვეთა კურიერთან გადახდით: {p['amount']['amount_minor'] / 100:g}₾")
            return public(p)
        hold_id = (pm.get("funding") or {}).get("hold_id")
        try:
            if hold_id:  # PREAUTH_MODE=intent: hold-იდან ვჭრით
                h = holds.get(p["_intent_id"])
                if h is None or h["hold_id"] != hold_id or h["status"] != "held":
                    raise ProviderError("hold not found or not held")
                p["provider"].update(pay_id=h["_pay_id"], hold_id=hold_id)
                by_pay_id[h["_pay_id"]] = ("payment", p["payment_id"])
                p["status"] = "capturing"
                prepare_capture(h["_pay_id"], pm)
                s = prov.complete(h["_pay_id"], pm["amount"]["amount_minor"])
            else:  # PREAUTH_MODE=cart: ახალი preAuth კალათის თანხაზე
                cart = p["_cart"]
                sub = sum(int(i["unit_price"]["amount_minor"]) * int(i["quantity"]) for i in cart.get("items") or [])
                res = prov.create(merchant_payment_id=pm["id"], total_minor=pm["amount"]["amount_minor"],
                                  subtotal_minor=sub, shipping_minor=pm["amount"]["amount_minor"] - sub,
                                  currency=pm["amount"]["currency"],
                                  return_url=f"{base}/pay/return?payment_id={p['payment_id']}",
                                  callback_url=f"{base}/tbc/callback", expiration_minutes=12)
                p["provider"]["pay_id"], p["approval_url"] = res["pay_id"], res.get("approval_url")
                prepare_capture(res["pay_id"], pm)
                p["status"] = "pending_customer"
                by_pay_id[res["pay_id"]] = ("payment", p["payment_id"])
                s = res
        except ProviderError as exc:
            p.update(status="declined", decline={**_decline(None), "message_ka": "ბანკთან კავშირი ვერ დამყარდა."})
            outcome(p, "failed")
            audit_event(bg, "payment.declined", p, f"პროვაიდერის შეცდომა: {exc}")
            return public(p)
        audit_event(bg, "payment.created", p, f"გადახდა დაიწყო ({prov.mode})")
        with lock:
            apply_payment(p, s["status"], s.get("result_code"), bg)
        return public(p)

    @app.post("/payments", status_code=201)
    def create_payment(req: PayRequest, bg: BackgroundTasks) -> dict:
        with lock:
            if req.cart_id in by_cart:  # Idempotency-Key = cart_id: ერთი კალათა = ერთი გადახდა
                p = payments[by_cart[req.cart_id]]
                refresh_payment(p, bg)
                return public(p)
        cart = call(mandate, "GET", f"/mandates/{req.cart_id}", "MANDATE")
        p = {"payment_id": new_id("pay"), "status": "processing", "cart_id": req.cart_id, "payment_mandate_id": None,
             "order_id": None, "amount": cart["total"], "decision": None, "decline": None, "human_prompt": None,
             "approval_url": None, "refunded": 0, "provider": {"mode": prov.mode, "pay_id": None, "hold_id": None},
             "_trace_id": cart["trace_id"], "_intent_id": cart.get("intent_id"), "_cart": cart,
             "_checkout": req.checkout}
        with lock:
            if req.cart_id in by_cart:
                return public(payments[by_cart[req.cart_id]])
            payments[p["payment_id"]] = p
            by_cart[req.cart_id] = p["payment_id"]
        try:
            d = call(firewall, "POST", "/firewall/decide", "FIREWALL",
                     json={"trace_id": cart["trace_id"], "action": "pay", "cart_id": req.cart_id})
        except ServiceError:  # fail-closed
            p.pop("_checkout", None)
            p.update(status="blocked", decision={"decision_id": None, "verdict": "block",
                                                 "explanation_ka": "Firewall არ პასუხობს, გადახდა შეჩერებულია."})
            return public(p)
        p["decision"] = {"decision_id": d["decision_id"], "verdict": d["verdict"],
                         "explanation_ka": d.get("explanation_ka", ""),
                         "reason_codes": [r.get("code") for r in d.get("reasons") or []]}
        if d["verdict"] == "block":
            p["status"] = "blocked"
            p.pop("_checkout", None)
            audit_event(bg, "payment.blocked", p, "Firewall-მა გადახდა დაბლოკა")
            return public(p)
        if d["verdict"] == "ask_human":
            p.update(status="requires_human", human_prompt=d.get("human_prompt"), _ask_decision=d["decision_id"])
            return public(p)
        return capture(p, d, bg)

    @app.post("/payments/{payment_id}/resume")
    def resume(payment_id: str, req: ResumeRequest, bg: BackgroundTasks) -> dict:
        p = payments.get(payment_id)
        if p is None:
            raise ServiceError("NOT_FOUND", "გადახდა ვერ მოიძებნა", "payment not found", status=404)
        if p["status"] != "requires_human":
            raise ServiceError("NOT_WAITING", "ეს გადახდა დასტურს არ ელოდება", f"status is {p['status']}", status=409)
        decision = call(firewall, "GET", f"/firewall/decisions/{req.decision_id}", "FIREWALL")
        v = call(firewall, "POST", "/firewall/verify", "FIREWALL", json={"decision": decision})
        if not v["valid"] or decision.get("based_on") != p["_ask_decision"] \
                or (v["subject"] or {}).get("cart_id") != p["cart_id"]:
            raise ServiceError("DECISION_INVALID", "გადაწყვეტილება ამ გადახდას არ ეკუთვნის",
                               "decision does not match this payment", status=403)
        if v["verdict"] != "allow":
            p.pop("_checkout", None)
            p.update(status="rejected_by_human", human_prompt=None,
                     decision={"decision_id": decision["decision_id"], "verdict": v["verdict"],
                               "explanation_ka": "მომხმარებელმა გადახდა უარყო."})
            return public(p)
        p["human_prompt"] = None
        return capture(p, {**decision, "explanation_ka": "თქვენ დაადასტურეთ გადახდა."}, bg)

    @app.get("/payments/{payment_id}")
    def get_payment(payment_id: str, bg: BackgroundTasks) -> dict:
        p = payments.get(payment_id)
        if p is None:
            raise ServiceError("NOT_FOUND", "გადახდა ვერ მოიძებნა", "payment not found", status=404)
        refresh_payment(p, bg)
        return public(p)

    @app.post("/payments/{payment_id}/store-order")
    def store_order(payment_id: str, req: StoreOrderRequest, bg: BackgroundTasks) -> dict:
        """ნამდვილი მაღაზია: შეკვეთის სტატუსი მაღაზიიდან (მიტანა, დაბრუნების მოთხოვნის პასუხი).
        თუ მაღაზიამ თანხა დააბრუნა (ადმინმა მოთხოვნა დაადასტურა ან შეკვეთა გააუქმა), ჩანაწერიც ახლდება."""
        p = payments.get(payment_id)
        if p is None or (p.get("provider") or {}).get("mode") != "merchant" or not p["provider"].get("store_order_id"):
            raise ServiceError("NOT_FOUND", "მაღაზიის შეკვეთა ვერ მოიძებნა", "store order not found", status=404)
        account = req.checkout.get("account")
        if not account:
            raise ServiceError("STORE_ACCOUNT_MISSING", "მაღაზიის ანგარიში დაკავშირებული არ არის.",
                               "Store session missing", status=409)
        try:
            order = StoreCheckout(stores[p["provider"]["merchant_id"]]).get_order(account, p["provider"]["store_order_id"])
        except CheckoutError as exc:
            raise ServiceError(exc.code, exc.message_ka, exc.code, status=409) from None
        with lock:
            store_refunded = order.get("refunded_minor", 0)
            if store_refunded > p["refunded"] and p["status"] in ("captured", "partially_refunded"):
                delta = store_refunded - p["refunded"]
                p["refunded"] = store_refunded
                p["status"] = "refunded" if store_refunded >= p["amount"]["amount_minor"] else "partially_refunded"
                later(bg, notify_firewall, "payment.refunded", p, {**p["amount"], "amount_minor": delta})
                audit_event(bg, "payment.refunded", p, f"მაღაზიამ დააბრუნა {delta / 100:g}₾")
            elif order["status"] == "cancelled" and p["status"] == "pay_on_delivery":
                p["status"] = "cancelled"
                audit_event(bg, "payment.cancelled", p, "მაღაზიამ შეკვეთა გააუქმა")
            view = store_order_view(order)
            p["store_order"] = view
        return {**public(p), "store_order": view}

    # ---------------- callback / return ----------------

    @app.post("/tbc/callback")
    def tbc_callback(body: CallbackBody, bg: BackgroundTasks) -> dict:
        # callback-ის შინაარსს არ ვენდობით: ვიღებთ მხოლოდ ID-ს და სტატუსს პროვაიდერს ვეკითხებით
        ref = by_pay_id.get(body.PaymentId)
        if ref and ref[0] == "hold":
            refresh_hold(holds[ref[1]])
        elif ref:
            refresh_payment(payments[ref[1]], bg)
        return {"ok": True}

    @app.post("/admin/demo/decline")
    def demo_decline(body: dict) -> dict:
        """დემოს პანელი (მხოლოდ TBC_MODE=mock): ბანკი შემდეგ ჩამოჭრას (completion) უარყოფს. {"result_code": null} აუქმებს."""
        if not isinstance(prov, MockProvider):
            raise ServiceError("NOT_FOUND", "მხოლოდ mock რეჟიმში", "demo controls are mock-only", status=404)
        code = body.get("result_code", "decline_not_sufficient_funds")
        prov.force_next_decline(code)
        return {"ok": True, "next_decline": code}

    @app.get("/pay/return", response_class=HTMLResponse)
    def pay_return() -> str:
        return ("<!doctype html><meta charset='utf-8'><title>Agent Guard</title>"
                "<p style='font-family:sans-serif'>ბანკის გვერდი დასრულდა. შეგიძლიათ დახუროთ ეს ფანჯარა "
                "და დაბრუნდეთ Agent Guard-ში.</p>")

    # ---------------- refund ----------------

    def firewall_refund(p: dict, req: RefundRequest) -> dict:
        """Firewall decide(action=refund) + /verify. checkout (მაღაზიის სესია) Firewall-ს არ ეგზავნება."""
        refund_request = req.model_dump(mode="json", exclude_none=True, exclude={"checkout"})
        d = call(firewall, "POST", "/firewall/decide", "FIREWALL",
                 json={"trace_id": p["_trace_id"], "action": "refund", "refund_request": refund_request})
        v = call(firewall, "POST", "/firewall/verify", "FIREWALL", json={"decision": d})
        subject = v.get("subject") or {}
        if not v["valid"] or subject.get("payment_id") != p["payment_id"] or subject.get("amount") != req.amount:
            raise ServiceError("DECISION_INVALID", "Firewall-ის პასუხი არასანდოა", "Bad refund decision", status=403)
        if v["verdict"] != "allow":
            raise ServiceError("REFUND_NOT_ALLOWED", d.get("explanation_ka") or "Firewall-მა დაბრუნება არ დაუშვა",
                               "Firewall blocked refund", status=403, details={"reasons": d.get("reasons")})
        return d

    def store_refund(p: dict, req: RefundRequest, bg: BackgroundTasks) -> dict:
        """ნამდვილი მაღაზია: დაბრუნებას მაღაზია ასრულებს თავისი წესით (მიტანამდე გაუქმება, მერე მოთხოვნა)."""
        account = (req.checkout or {}).get("account")
        if not account:
            raise ServiceError("STORE_ACCOUNT_MISSING", "მაღაზიის ანგარიში დაკავშირებული არ არის.",
                               "Store session missing", status=409)
        if p["status"] not in ("captured", "partially_refunded", "pay_on_delivery"):
            raise ServiceError("REFUND_NOT_ALLOWED", "ამ გადახდის დაბრუნება ახლა შეუძლებელია",
                               f"Payment status is {p['status']}", status=409)
        paid = p["status"] != "pay_on_delivery"  # კურიერთან: ჩვენით ფული არ გასულა, Firewall-ის ჩანაწერიც არ არის
        remaining = p["amount"]["amount_minor"] - p["refunded"]
        if paid and int(req.amount.get("amount_minor", 0)) != remaining:
            raise ServiceError("PARTIAL_REFUND_UNSUPPORTED", "ამ მაღაზიაში თანხა მთლიან შეკვეთაზე ბრუნდება "
                               f"({remaining / 100:g}₾). ნაწილობრივ დაბრუნებას მაღაზიის საიტზე ნივთების არჩევით მოითხოვ.",
                               "Store refunds whole orders", status=409)
        decision_id = firewall_refund(p, req)["decision_id"] if paid else None
        mid = p["provider"]["merchant_id"]
        reason = REFUND_REASONS_KA.get(req.reason_code or "", "მყიდველმა თანხის დაბრუნება მოითხოვა")
        try:
            kind, order = StoreCheckout(stores[mid]).refund(account, p["provider"]["store_order_id"],
                                                            f"{reason} (Agent Guard)")
        except CheckoutError as exc:
            raise ServiceError(exc.code, exc.message_ka, exc.code, status=409) from None
        with lock:
            if kind == "cancelled" and paid:
                p["refunded"] += remaining
                p["status"] = "refunded"
                later(bg, notify_firewall, "payment.refunded", p, {**p["amount"], "amount_minor": remaining})
                audit_event(bg, "payment.refunded", p, f"შეკვეთა გაუქმდა მაღაზიაში, დაბრუნდა {remaining / 100:g}₾")
                status = "refunded"
            elif kind == "cancelled":
                p["status"] = "cancelled"
                audit_event(bg, "payment.cancelled", p, "შეკვეთა (კურიერთან გადახდით) გაუქმდა მაღაზიაში")
                status = "cancelled"
            else:
                p["store_refund"] = "requested"
                audit_event(bg, "payment.refund_requested", p, f"მაღაზიას გაეგზავნა დაბრუნების მოთხოვნა: {reason}")
                status = "refund_requested"
        return {"refund_id": new_id("rf"), "payment_id": p["payment_id"], "status": status,
                "payment_status": p["status"], "amount": req.amount, "decision_id": decision_id,
                "store_order": store_order_view(order),
                "refunded_total": {"amount_minor": p["refunded"], "currency": p["amount"]["currency"]}}

    @app.post("/refunds")
    def refund(req: RefundRequest, bg: BackgroundTasks) -> dict:
        p = payments.get(req.payment_id)
        if p is None:
            raise ServiceError("NOT_FOUND", "გადახდა ვერ მოიძებნა", f"{req.payment_id} not found", status=404)
        if (p.get("provider") or {}).get("mode") == "merchant":
            return store_refund(p, req, bg)
        refresh_payment(p, bg)
        if p["status"] not in ("captured", "partially_refunded"):
            raise ServiceError("REFUND_NOT_ALLOWED", "ამ გადახდის დაბრუნება ახლა შეუძლებელია",
                               f"Payment status is {p['status']}", status=409)
        if req.amount.get("currency") != p["amount"]["currency"]:
            raise ServiceError("CURRENCY_MISMATCH", "ვალუტა არ ემთხვევა", "Currency mismatch", status=409)
        d = firewall_refund(p, req)
        amount_minor = int(req.amount["amount_minor"])
        try:
            s = prov.cancel(p["provider"]["pay_id"], amount_minor)
        except ProviderError as exc:
            raise ServiceError("PROVIDER_UNAVAILABLE", "ბანკმა დაბრუნება ვერ შეასრულა", str(exc), status=503) from None
        with lock:
            p["refunded"] += amount_minor
            p["status"] = STATUS_MAP.get(s["status"] or "", p["status"])
            later(bg, notify_firewall, "payment.refunded", p, req.amount)
            refunds = prov.chain_info(p["provider"]["pay_id"]).get("refunds") if hasattr(prov, "chain_info") else None
            note = f" · devnet tx {refunds[-1]['signature']}" if refunds else ""
            audit_event(bg, "payment.refunded", p, f"დაბრუნდა {amount_minor / 100:g}₾{note}")
        return {"refund_id": new_id("rf"), "payment_id": p["payment_id"], "status": p["status"],
                "amount": req.amount, "decision_id": d["decision_id"],
                "refunded_total": {"amount_minor": p["refunded"], "currency": p["amount"]["currency"]},
                **({"chain": prov.chain_info(p["provider"]["pay_id"])} if hasattr(prov, "chain_info") else {})}

    return app


def __getattr__(name: str):
    if name == "app":
        return create_app()
    raise AttributeError(name)
