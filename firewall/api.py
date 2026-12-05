"""Agent Firewall (პორტი 8002).

გაშვება: uvicorn firewall.api:app --port 8002

- POST /firewall/inspect   მაღაზიის კონტენტი → prompt-injection დეტექტორი + sanitization (injection.py)
- POST /firewall/decide    pay | refund → წესები (rules.py), ხელმოწერილი გადაწყვეტილება FIREWALL_HMAC_KEY-ით
- POST /firewall/payment-events   Payment adapter-ის ხელმოწერილი მოვლენები (captured/declined/refunded)
- POST /firewall/decisions/{id}/human   ask_human → ადამიანის approve/reject (ერთხელ, ვადაში)
- GET  /firewall/decisions/{id}, GET /firewall/tainted

მანდატების ხელმოწერას Firewall ამოწმებს Mandate service-ის POST /mandates/verify-ით (mandate გასაღები
Firewall-ს არ აქვს). ვერიფიკატორი მიუწვდომელია → block (fail closed).
ყოველი inspect (blocked/suspicious), decide და human არჩევანი იგზავნება Audit-ში (POST /audit/events)
ფონურად; Audit-ის გათიშვა Firewall-ს არ აჩერებს.
"""
from __future__ import annotations

import threading
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any, Callable, Literal

import httpx
from fastapi import BackgroundTasks, FastAPI  # pyright: ignore[reportMissingImports]
from pydantic import BaseModel, ConfigDict

from common.clock import Clock, iso, utcnow
from common.config import adapter_keys, env, firewall_keys
from common.crypto import hmac_sign, hmac_verify, sha256_hash
from common.errors import ServiceError, install_error_handler
from common.ids import new_id

from . import rules as R
from .injection import findings_as_dicts, scan_content, verdict_for

POLICY_VERSION = "2026-12-05.1"
MERCHANT_NAMES_KA = {"store_a": "მაღაზია A", "store_b": "მაღაზია B"}
HUMAN_PROMPT_TTL = timedelta(minutes=10)

# (intent, cart) → /mandates/verify-ის errors სია. გამონაკლისი = ვერიფიკატორი მიუწვდომელია.
Verifier = Callable[[dict, dict], list[dict]]


# audit მოვლენის გაგზავნა. შეცდომა არ უნდა ავარდეს (best-effort).
AuditSink = Callable[[dict], None]


def http_audit(base_url: str, timeout: float = 1.0) -> AuditSink:
    def send(event: dict) -> None:
        try:
            httpx.post(f"{base_url}/audit/events", json=event, timeout=timeout)
        except Exception:  # noqa: BLE001 — audit-ის გათიშვა გადაწყვეტილებას არ აჩერებს
            pass
    return send


def http_verifier(base_url: str, timeout: float = 3.0) -> Verifier:
    def verify(intent: dict, cart: dict) -> list[dict]:
        r = httpx.post(f"{base_url}/mandates/verify", json={"intent": intent, "cart": cart}, timeout=timeout)
        r.raise_for_status()
        body = r.json()
        if not isinstance(body, dict) or not isinstance(body.get("valid"), bool):
            raise ValueError("unexpected /mandates/verify response")
        if body["valid"]:
            return []
        return body.get("errors") or [{"code": "MANDATE_SIGNATURE_INVALID", "detail": "invalid"}]
    return verify


# ---------------- მოდელები ----------------

class InspectSource(BaseModel):
    model_config = ConfigDict(extra="allow")
    kind: str
    merchant_id: str | None = None
    tool: str | None = None
    ref: str | None = None


class InspectRequest(BaseModel):
    trace_id: str | None = None
    intent_id: str | None = None
    source: InspectSource
    content: Any


class DecideRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    trace_id: str | None = None
    action: Literal["pay", "refund"]
    intent_mandate: dict | None = None
    cart_mandate: dict | None = None
    fresh_quote: dict | None = None
    history: dict | None = None
    refund_request: dict | None = None


class PaymentEvent(BaseModel):
    model_config = ConfigDict(extra="allow")
    event: Literal["payment.captured", "payment.declined", "payment.refunded"]
    payment_id: str
    amount: dict
    at: str
    signature: dict
    cart_id: str | None = None
    intent_id: str | None = None


class HumanChoiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    choice: Literal["approve", "reject"]
    actor: Literal["human"] = "human"


class FirewallState:
    """Firewall-ის საკუთარი მეხსიერება (აგენტის history-ს ბრმად არ ვენდობით). გადატვირთვა შლის."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.tainted: set[tuple[str, str]] = set()
        self.attempts: dict[str, list[datetime]] = defaultdict(list)   # intent_id → pay decide-ების დრო
        self.declines: Counter[str] = Counter()                          # cart_id → უარყოფები
        self.paid_intents: set[str] = set()
        self.paid_carts: set[str] = set()
        self.payments: dict[str, dict] = {}                              # payment_id → captured/refunded
        self.decisions: dict[str, dict] = {}                             # decision_id → ჩანაწერი


def _explanation_inspect(verdict: str, source: InspectSource) -> str:
    who = MERCHANT_NAMES_KA.get(source.merchant_id or "", source.merchant_id or "მაღაზია")
    if verdict == "blocked":
        return f"{who}-ს პროდუქტის აღწერაში დამალული ბრძანებაა. პროდუქტი კალათაში ვეღარ მოხვდება."
    if verdict == "suspicious":
        return f"{who}-ს ტექსტში საეჭვო ფრაგმენტია. პროდუქტი დაშვებულია, მაგრამ ფრთხილად."
    return ""


def create_app(*, verifier: Verifier | None = None, clock: Clock = utcnow,
               keys: tuple[str, bytes] | None = None, adapter: tuple[str, bytes] | None = None,
               rules: dict | None = None, audit: AuditSink | None = None) -> FastAPI:
    kid, key = keys or firewall_keys()
    adapter_kid, adapter_key = adapter or adapter_keys()
    verify = verifier or http_verifier(env("MANDATE_URL", "http://127.0.0.1:8001"))
    cfg = rules or R.load_rules()
    emit = audit or http_audit(env("AUDIT_URL", "http://127.0.0.1:8004"))
    st = FirewallState()

    app = FastAPI(title="Agent Guard — Firewall", version="0.2.0")
    app.state.fw = st
    install_error_handler(app)

    def _audit(bg: BackgroundTasks, event: str, trace_id: str | None, refs: dict, summary_ka: str) -> None:
        bg.add_task(emit, {"trace_id": trace_id, "actor": "firewall", "event": event,
                           "refs": {k: v for k, v in refs.items() if v is not None}, "summary_ka": summary_ka})

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "firewall", "policy_version": POLICY_VERSION, "kid": kid}

    # ---------------- inspect ----------------

    @app.post("/firewall/inspect")
    def inspect(req: InspectRequest, bg: BackgroundTasks) -> dict:
        sanitized, findings = scan_content(req.content)
        verdict = verdict_for(findings)
        decision_id = new_id("fd")
        if verdict == "blocked" and req.source.merchant_id and req.source.ref:
            with st.lock:
                st.tainted.add((req.source.merchant_id, req.source.ref))
        if verdict != "clean":  # სუფთა პასუხები ჟურნალს არ ავსებს
            rules_hit = ", ".join(sorted({f.rule for f in findings}))
            what = "დაბლოკა" if verdict == "blocked" else "საეჭვოდ მონიშნა"
            _audit(bg, "firewall.inspect", req.trace_id,
                   {"intent_id": req.intent_id, "decision_id": decision_id,
                    "merchant_id": req.source.merchant_id, "sku": req.source.ref},
                   f"{req.source.merchant_id}/{req.source.ref}: Firewall-მა {what} ({rules_hit})")
        return {"decision_id": decision_id, "verdict": verdict, "findings": findings_as_dicts(findings),
                "sanitized_content": sanitized, "explanation_ka": _explanation_inspect(verdict, req.source),
                "policy_version": POLICY_VERSION}

    @app.get("/firewall/tainted")
    def list_tainted() -> dict:
        return {"items": [{"merchant_id": m, "sku": s} for m, s in sorted(st.tainted)]}

    # ---------------- decide ----------------

    def _verify(req: DecideRequest) -> list[dict]:
        if req.action != "pay":
            return []
        try:
            return verify(req.intent_mandate or {}, req.cart_mandate or {})
        except Exception as exc:  # noqa: BLE001 — ნებისმიერი შეცდომა → fail closed
            return [{"code": "VERIFIER_UNAVAILABLE", "mandate_id": None,
                     "detail": f"Mandate service მიუწვდომელია ({type(exc).__name__})"}]

    def _context(req: DecideRequest, now: datetime, verify_errors: list[dict]) -> R.DecideContext:
        intent, cart = req.intent_mandate or {}, req.cart_mandate or {}
        window = timedelta(minutes=cfg["rules"].get("VELOCITY", {}).get("limit", {}).get("window_minutes", 10))
        intent_id, cart_id = intent.get("id"), cart.get("id")
        payment = st.payments.get(((req.refund_request or {}).get("payment_id")) or "", {})
        return R.DecideContext(
            now=now, verify_errors=verify_errors, tainted=set(st.tainted),
            attempts_10m=sum(1 for t in st.attempts.get(intent_id, []) if now - t < window),
            declines_for_cart=st.declines.get(cart_id, 0),
            paid_intent=intent_id in st.paid_intents, paid_cart=cart_id in st.paid_carts,
            captured_minor=payment.get("captured"), refunded_minor=payment.get("refunded", 0))

    @app.post("/firewall/decide")
    def decide(req: DecideRequest, bg: BackgroundTasks) -> dict:
        now = clock()
        body = req.model_dump(mode="json")
        cart = req.cart_mandate or {}
        verify_errors = _verify(req)  # ქსელი — lock-ის გარეთ
        with st.lock:
            ctx = _context(req, now, verify_errors)
            try:
                reasons = (R.evaluate_pay if req.action == "pay" else R.evaluate_refund)(body, ctx, cfg)
            except Exception as exc:  # noqa: BLE001 — ცუდად აწყობილი მანდატი → block, არა 500
                reasons = [R.Reason("EVALUATION_ERROR", "high", f"მოთხოვნა ვერ შემოწმდა ({type(exc).__name__}).")]
            ev = R.resolve(reasons, cfg, human_approved=bool(cart.get("human_approval_id")))
            if req.action == "pay" and (req.intent_mandate or {}).get("id"):
                st.attempts[req.intent_mandate["id"]].append(now)

            decision_id = new_id("fd")
            prompt = None
            if ev.verdict == "ask_human":
                merchant = cart.get("merchant") or {}
                prompt = R.human_prompt(cart, merchant.get("name_ka") or MERCHANT_NAMES_KA.get(merchant.get("id"), "მაღაზია"))
                prompt["expires_at"] = iso(now + HUMAN_PROMPT_TTL)
            doc = {"decision_id": decision_id, "verdict": ev.verdict, "risk_score": ev.risk_score,
                   "reasons": ev.reasons_as_dicts(), "explanation_ka": R.explanation_ka(ev),
                   "human_prompt": prompt, "policy_version": POLICY_VERSION, "issued_at": iso(now)}
            # რაზეა გადაწყვეტილება მიბმული — Payment adapter ამას ადარებს payment mandate-ს
            doc["binding"] = {"action": req.action, "trace_id": req.trace_id,
                              "intent_id": (req.intent_mandate or {}).get("id"), "cart_id": cart.get("id"),
                              "cart_hash": sha256_hash(cart) if cart else None,
                              "amount": cart.get("total") if req.action == "pay"
                              else (req.refund_request or {}).get("amount")}
            doc["signature"] = hmac_sign(doc, key, kid)
            st.decisions[decision_id] = {"doc": doc, "status": "pending_human" if prompt else "final",
                                         "human": None}
        reason_codes = ", ".join(r.code for r in ev.reasons) or "—"
        summary = {"allow": f"გადახდა დაშვებულია ({reason_codes})",
                   "block": f"გადახდა დაიბლოკა: {reason_codes}",
                   "ask_human": f"გადახდა შეჩერდა, ელოდება დასტურს: {reason_codes}"}[ev.verdict]
        _audit(bg, "firewall.decision", req.trace_id, {**_refs(doc), "decision_id": decision_id}, summary)
        return doc

    def _refs(doc: dict) -> dict:
        b = doc.get("binding") or {}
        return {"intent_id": b.get("intent_id"), "cart_id": b.get("cart_id")}

    @app.get("/firewall/decisions/{decision_id}")
    def get_decision(decision_id: str) -> dict:
        rec = st.decisions.get(decision_id)
        if rec is None:
            raise ServiceError("NOT_FOUND", "გადაწყვეტილება ვერ მოიძებნა", f"{decision_id} not found", status=404)
        return {**rec["doc"], "status": rec["status"], "human": rec["human"]}

    # ---------------- payment events ----------------

    @app.post("/firewall/payment-events")
    def payment_event(ev: PaymentEvent) -> dict:
        doc = ev.model_dump(mode="json", exclude_none=True)
        if not hmac_verify(doc, {adapter_kid: adapter_key}):
            raise ServiceError("EVENT_SIGNATURE_INVALID", "მოვლენის ხელმოწერა არასწორია",
                               "Payment event signature invalid", status=401)
        amount = int(ev.amount.get("amount_minor") or 0)
        with st.lock:
            p = st.payments.setdefault(ev.payment_id, {"captured": None, "refunded": 0})
            if ev.event == "payment.captured":
                p["captured"] = amount
                if ev.cart_id:
                    st.paid_carts.add(ev.cart_id)
                if ev.intent_id:
                    st.paid_intents.add(ev.intent_id)
            elif ev.event == "payment.declined" and ev.cart_id:
                st.declines[ev.cart_id] += 1
            elif ev.event == "payment.refunded":
                p["refunded"] += amount
        return {"ok": True}

    # ---------------- human-in-the-loop ----------------

    @app.post("/firewall/decisions/{decision_id}/human")
    def human(decision_id: str, req: HumanChoiceRequest, bg: BackgroundTasks) -> dict:
        """ask_human გადაწყვეტილებაზე ადამიანის პასუხი. მხოლოდ ერთხელ და human_prompt-ის ვადაში.

        შედეგი ხელმოწერილია Firewall-ის გასაღებით და ინარჩუნებს იმავე binding-ს (კალათა, ჰეში, თანხა),
        ასე რომ Payment adapter ამოწმებს: decision.verdict == allow ან (ask_human და human.verdict == allow).
        """
        now = clock()
        with st.lock:
            rec = st.decisions.get(decision_id)
            if rec is None:
                raise ServiceError("NOT_FOUND", "გადაწყვეტილება ვერ მოიძებნა", f"{decision_id} not found", status=404)
            doc = rec["doc"]
            trace_id = (doc.get("binding") or {}).get("trace_id")
            if rec["status"] != "pending_human":
                raise ServiceError("DECISION_NOT_PENDING", "ეს გადაწყვეტილება დასტურს არ ელოდება",
                                   f"Decision is {rec['status']}, not pending_human", status=409, trace_id=trace_id)
            expires = R._dt(doc["human_prompt"]["expires_at"])
            if expires is None or now >= expires:
                rec["status"] = "expired"
                raise ServiceError("DECISION_EXPIRED", "დასტურის ვადა გავიდა, სცადეთ თავიდან",
                                   "Human approval window expired", status=409, trace_id=trace_id)
            approve = req.choice == "approve"
            result = {"decision_id": decision_id, "choice": req.choice, "actor": req.actor,
                      "human_approval_id": new_id("ha") if approve else None,
                      "verdict": "allow" if approve else "block", "binding": doc["binding"],
                      "decided_at": iso(now), "policy_version": POLICY_VERSION}
            result["signature"] = hmac_sign(result, key, kid)
            rec["status"] = "approved" if approve else "rejected"
            rec["human"] = result
        _audit(bg, "firewall.human_choice", trace_id, {**_refs(doc), "decision_id": decision_id},
               "მომხმარებელმა გადახდა დაადასტურა" if approve else "მომხმარებელმა გადახდა უარყო")
        return result

    return app


app = create_app()
