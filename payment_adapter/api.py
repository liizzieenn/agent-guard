"""Payment adapter — სტაბი v0.2 (პორტი 8003). მფლობელი: წევრი 3.

მხოლოდ mock: TBC-ს არ მიმართავს, hold მაშინვე `held`-ია, გადახდა მაშინვე `captured`. ნაკადი კი
v0.2-ისაა, რომ Mandate service-მა, Firewall-მა და აგენტმა ერთად იმუშაონ:
  POST /holds {intent_id}            → hold → Mandate: funding held
  POST /payments {cart_id}           → Firewall /decide → allow: Mandate /mandates/payments → capture
                                       ask_human: requires_human, ელოდება /resume-ს
  POST /payments/{id}/resume {decision_id} → Firewall /verify (based_on, subject) → capture ან rejected_by_human
  GET  /payments/{id}
  გადახდა კურიერთან (intent.funding.mode = on_delivery): TBC არ მონაწილეობს. Firewall-ის allow-ით იქმნება Payment
  მანდატი და შეკვეთა სტატუსით pay_on_delivery (თანხას კურიერი იღებს).

TODO (წევრი 3): TBC sandbox (TBC_MODE=sandbox), mock checkout გვერდი სატესტო ღილაკებით, /simulate,
callback (body მხოლოდ {PaymentId} → ყოველთვის GET status), merchant checkout, refund-ები,
merchant_payment_event, POST /firewall/outcomes, audit, PREAUTH_MODE=cart.
"""
import httpx
from fastapi import FastAPI, Header

from common import config
from common.auth import bearer
from common.errors import ServiceError, install_error_handler
from common.http import HttpClient
from common.ids import new_id


def create_app(mandate: HttpClient | None = None, firewall: HttpClient | None = None, *,
               service_token: str | None = None) -> FastAPI:
    mandate = mandate or httpx.Client(base_url=config.env("MANDATE_URL", "http://127.0.0.1:8001"), timeout=3.0)
    firewall = firewall or httpx.Client(base_url=config.env("FIREWALL_URL", "http://127.0.0.1:8002"), timeout=3.0)
    svc_headers = bearer(service_token or config.service_token())
    tbc_mode = config.env("TBC_MODE", "mock")
    app = FastAPI(title="Agent Guard — Payment adapter (stub v0.2)", version="0.2.0-stub")
    install_error_handler(app)
    payments: dict[str, dict] = {}
    by_cart: dict[str, str] = {}
    holds: dict[str, dict] = {}

    def call(client: HttpClient, method: str, url: str, **kw) -> dict:
        r = client.request(method, url, **kw)
        body = r.json()
        if r.status_code >= 400:
            err = body.get("error", {}) if isinstance(body, dict) else {}
            raise ServiceError(err.get("code", "UPSTREAM_ERROR"), err.get("message_ka", "შეცდომა"),
                               err.get("message_en", str(body)), status=r.status_code)
        return body

    def public(p: dict) -> dict:
        return {k: v for k, v in p.items() if not k.startswith("_")}

    def capture(p: dict, decision: dict) -> dict:
        try:
            pm = call(mandate, "POST", "/mandates/payments", headers=svc_headers,
                      json={"cart_id": p["cart_id"], "decision_id": decision["decision_id"]})
        except ServiceError as exc:  # Mandate service-მა Payment მანდატზე უარი თქვა → არ ვიხდით
            p.update(status="blocked", decision={"decision_id": decision["decision_id"], "verdict": "block",
                                                 "explanation_ka": exc.message_ka, "code": exc.code})
            return public(p)
        if pm["funding"]["mode"] == "on_delivery":  # კურიერთან: TBC არ მონაწილეობს, შეკვეთა Firewall-ის allow-ით
            call(mandate, "POST", f"/mandates/payments/{pm['id']}/outcome", headers=svc_headers,
                 json={"status": "pay_on_delivery"})
            p.update(status="pay_on_delivery", payment_mandate_id=pm["id"], order_id=new_id("ord"),
                     decision={"decision_id": decision["decision_id"], "verdict": "allow",
                               "explanation_ka": decision.get("explanation_ka") or "შეკვეთა დაშვებულია."},
                     provider={"mode": "on_delivery", "pay_id": None, "hold_id": None})
            return public(p)
        # mock: ბანკი მაშინვე ადასტურებს. sandbox-ში აქ იქნება /completion და GET status.
        call(mandate, "POST", f"/mandates/payments/{pm['id']}/outcome", headers=svc_headers,
             json={"status": "captured"})
        p.update(status="captured", payment_mandate_id=pm["id"], order_id=new_id("ord"),
                 decision={"decision_id": decision["decision_id"], "verdict": "allow",
                           "explanation_ka": decision.get("explanation_ka") or "გადახდა დაშვებულია."},
                 provider={"mode": "mock", "pay_id": None, "hold_id": pm["funding"].get("hold_id")})
        return public(p)

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "payment_adapter", "tbc_mode": tbc_mode, "stub": True}

    @app.post("/holds", status_code=201)
    def create_hold(req: dict) -> dict:
        intent_id = req["intent_id"]
        if intent_id in holds:  # Idempotency: intent_id
            return holds[intent_id]
        intent = call(mandate, "GET", f"/mandates/{intent_id}")
        v = call(mandate, "POST", "/mandates/verify", json={"mandate": intent})
        if not v["valid"] or v["status"] != "awaiting_funds":
            raise ServiceError("INTENT_NOT_FUNDABLE", "ეს მიზანი დაფინანსებისთვის მზად არ არის",
                               f"intent valid={v['valid']} status={v['status']}", status=409)
        hold = {"hold_id": new_id("hd"), "intent_id": intent_id, "status": "held",
                "amount": intent["funding"]["hold_amount"], "approval_url": None, "mode": "mock"}
        call(mandate, "POST", f"/mandates/intents/{intent_id}/funding", headers=svc_headers,
             json={"status": "held", "hold_id": hold["hold_id"]})
        holds[intent_id] = hold
        return hold

    @app.post("/holds/{intent_id}/release")
    def release_hold(intent_id: str) -> dict:
        """გაუქმებული მიზანი (მაგ. მისამართის შეცვლა): დაბლოკილი თანხა თავისუფლდება. ნამდვილ TBC-ზე: hold-ის გაუქმება."""
        hold = holds.get(intent_id)
        if hold is None:
            raise ServiceError("HOLD_NOT_FOUND", "დაბლოკილი თანხა ვერ მოიძებნა", f"no hold for {intent_id}", status=404)
        hold["status"] = "released"
        return hold

    @app.post("/payments", status_code=201)
    def create_payment(req: dict, idempotency_key: str | None = Header(default=None)) -> dict:
        cart_id = req["cart_id"]
        if cart_id in by_cart:  # Idempotency-Key = cart_id: ერთი კალათა = ერთი გადახდა
            return public(payments[by_cart[cart_id]])
        cart = call(mandate, "GET", f"/mandates/{cart_id}")
        p = {"payment_id": new_id("pay"), "status": "processing", "cart_id": cart_id, "payment_mandate_id": None,
             "order_id": None, "amount": cart["total"], "decision": None, "decline": None, "human_prompt": None,
             "provider": {"mode": "mock", "pay_id": None, "hold_id": None}, "_trace_id": cart["trace_id"]}
        payments[p["payment_id"]] = p
        by_cart[cart_id] = p["payment_id"]
        try:
            d = call(firewall, "POST", "/firewall/decide",
                     json={"trace_id": cart["trace_id"], "action": "pay", "cart_id": cart_id})
        except (httpx.HTTPError, ServiceError):  # fail-closed
            p.update(status="blocked", decision={"decision_id": None, "verdict": "block",
                                                 "explanation_ka": "Firewall არ პასუხობს, გადახდა შეჩერებულია."})
            return public(p)
        p["decision"] = {"decision_id": d["decision_id"], "verdict": d["verdict"],
                         "explanation_ka": d.get("explanation_ka", ""),
                         "reason_codes": [r.get("code") for r in d.get("reasons") or []]}
        if d["verdict"] == "block":
            p["status"] = "blocked"
            return public(p)
        if d["verdict"] == "ask_human":
            p.update(status="requires_human", human_prompt=d.get("human_prompt"), _ask_decision=d["decision_id"])
            return public(p)
        return capture(p, d)

    @app.post("/payments/{payment_id}/resume")
    def resume(payment_id: str, req: dict) -> dict:
        p = payments.get(payment_id)
        if p is None:
            raise ServiceError("NOT_FOUND", "გადახდა ვერ მოიძებნა", "payment not found", status=404)
        if p["status"] != "requires_human":
            raise ServiceError("NOT_WAITING", "ეს გადახდა დასტურს არ ელოდება", f"status is {p['status']}", status=409)
        decision = call(firewall, "GET", f"/firewall/decisions/{req['decision_id']}")
        v = call(firewall, "POST", "/firewall/verify", json={"decision": decision})
        if not v["valid"] or decision.get("based_on") != p["_ask_decision"] \
                or (v["subject"] or {}).get("cart_id") != p["cart_id"]:
            raise ServiceError("DECISION_INVALID", "გადაწყვეტილება ამ გადახდას არ ეკუთვნის",
                               "decision does not match this payment", status=403)
        if v["verdict"] != "allow":
            p.update(status="rejected_by_human", human_prompt=None,
                     decision={"decision_id": decision["decision_id"], "verdict": v["verdict"],
                               "explanation_ka": "მომხმარებელმა გადახდა უარყო."})
            return public(p)
        p["human_prompt"] = None
        return capture(p, {**decision, "explanation_ka": "თქვენ დაადასტურეთ გადახდა."})

    @app.get("/payments/{payment_id}")
    def get_payment(payment_id: str) -> dict:
        if payment_id not in payments:
            raise ServiceError("NOT_FOUND", "გადახდა ვერ მოიძებნა", "payment not found", status=404)
        return public(payments[payment_id])

    return app


def __getattr__(name: str):
    if name == "app":
        return create_app()
    raise AttributeError(name)
