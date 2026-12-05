"""Agent Firewall v0.2 (პორტი 8002). მფლობელი: წევრი 2.

გაშვება: uvicorn firewall.api:app --port 8002

- POST /firewall/inspect   მაღაზიის კონტენტი → prompt-injection დეტექტორი + sanitization (injection.py)
- POST /firewall/decide    pay {cart_id} | refund → წესები (rules.py), ხელმოწერილი, ერთჯერადი გადაწყვეტილება
- POST /firewall/decisions/{id}/human   ask_human → ადამიანის approve/reject (UI_TOKEN, ერთხელ, ვადაში)
                                        → ახალი ხელმოწერილი allow/block (based_on, human_approval)
- POST /firewall/verify    {decision} → ხელმოწერის შემოწმება (Mandate service და adapter იყენებენ)
- POST /firewall/payment-events   Payment adapter-ის ხელმოწერილი მოვლენები (captured/declined/refunded)
- GET  /firewall/decisions/{id}, GET /firewall/tainted

v0.2: მანდატებს Firewall თვითონ იღებს Mandate service-დან cart_id-ით (გამომძახებელს არ ენდობა), ხელმოწერას
ამოწმებს POST /mandates/verify-ით (mandate გასაღები Firewall-ს არ აქვს), ახალ ფასს კი მაღაზიიდან get_quote-ით.
Mandate service მიუწვდომელია → block (fail closed). ყოველი inspect (blocked/suspicious), decide და human
არჩევანი იგზავნება Audit-ში (POST /audit/events) ფონურად; Audit-ის გათიშვა Firewall-ს არ აჩერებს.
"""
from __future__ import annotations

import threading
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Literal, Protocol

import httpx
from fastapi import BackgroundTasks, FastAPI, Request
from pydantic import BaseModel, ConfigDict

from common import config
from common.auth import require_token
from common.clock import Clock, iso, utcnow
from common.crypto import hmac_sign, hmac_verify, sha256_hash
from common.errors import ServiceError, install_error_handler
from common.http import HttpClient
from common.ids import new_id
from common.merchants import merchant_name, merchant_urls
from common.quotes import McpQuoteSource, QuoteSource, Unavailable

from . import rules as R
from .injection import findings_as_dicts, scan_content, verdict_for

POLICY_VERSION = "2026-12-05.2"
HUMAN_PROMPT_TTL = timedelta(minutes=10)
DECISION_TTL = timedelta(minutes=10)

# audit მოვლენის გაგზავნა. შეცდომა არ უნდა ავარდეს (best-effort).
AuditSink = Callable[[dict], None]


def http_audit(base_url: str, timeout: float = 1.0) -> AuditSink:
    def send(event: dict) -> None:
        try:
            httpx.post(f"{base_url}/audit/events", json=event, timeout=timeout)
        except Exception:  # noqa: BLE001 — audit-ის გათიშვა გადაწყვეტილებას არ აჩერებს
            pass
    return send


# ---------------- მანდატების წყარო ----------------

@dataclass
class Loaded:
    """decide-ისთვის საჭირო ყველაფერი, სანდო წყაროებიდან. cart=None → კალათა ვერ მოიძებნა."""
    intent: dict | None = None
    cart: dict | None = None
    verify_errors: list[dict] = field(default_factory=list)
    fresh_quote: dict | None = None
    replaced_cart: dict | None = None  # cart.replaces_cart_id-ის კალათა (ფასის ცვლილება → PRICE_REQUOTED)


class DocSource(Protocol):
    def load(self, cart_id: str) -> Loaded:
        """Intent, Cart, /mandates/verify-ის შეცდომები და მაღაზიის ახალი quote. გამონაკლისი = მიუწვდომელია."""
        ...


class MandateDocSource:
    """GET /mandates/{cart_id} და {intent_id} → POST /mandates/verify ორივეზე → get_quote მაღაზიიდან."""

    def __init__(self, mandate: HttpClient, quotes: QuoteSource):
        self.mandate, self.quotes = mandate, quotes

    def _get(self, mandate_id: str) -> dict | None:
        r = self.mandate.get(f"/mandates/{mandate_id}")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def load(self, cart_id: str) -> Loaded:
        cart = self._get(cart_id)
        if not cart or cart.get("type") != "cart_mandate":
            return Loaded()
        intent = self._get(str(cart.get("intent_id")))
        errors: list[dict] = []
        for doc in (intent, cart):
            if doc is None:
                continue
            r = self.mandate.post("/mandates/verify", json={"mandate": doc})
            r.raise_for_status()
            body = r.json()
            if not isinstance(body, dict) or not isinstance(body.get("valid"), bool):
                raise ValueError("unexpected /mandates/verify response")
            if not body["valid"]:
                errors += body.get("reasons") or [{"code": "MANDATE_SIGNATURE_INVALID", "detail": "invalid"}]
        try:  # მაღაზია არ პასუხობს → fresh_quote=None → PRICE_CHANGED (block)
            fresh = self.quotes.get_quote((cart.get("merchant") or {}).get("id", ""),
                                          (cart.get("quote") or {}).get("quote_id", ""))
        except Unavailable:
            fresh = None
        replaced = self._get(str(cart["replaces_cart_id"])) if cart.get("replaces_cart_id") else None
        return Loaded(intent=intent, cart=cart, verify_errors=errors, fresh_quote=fresh, replaced_cart=replaced)


def default_source() -> MandateDocSource:
    mandate = httpx.Client(base_url=config.env("MANDATE_URL", "http://127.0.0.1:8001"), timeout=3.0)
    return MandateDocSource(mandate, McpQuoteSource(merchant_urls()))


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
    """v0.2: pay-სთვის მხოლოდ cart_id. მანდატებს Firewall თვითონ იღებს (contracts/firewall_decide_request.json)."""
    model_config = ConfigDict(extra="forbid")
    trace_id: str | None = None
    action: Literal["pay", "refund"]
    cart_id: str | None = None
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
    """Firewall-ის საკუთარი მეხსიერება (აგენტს ბრმად არ ვენდობით). გადატვირთვა შლის."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.tainted: set[tuple[str, str]] = set()
        self.attempts: dict[str, list[datetime]] = defaultdict(list)   # intent_id → pay decide-ების დრო
        self.declines: Counter[str] = Counter()                          # cart_id → უარყოფები
        self.paid_intents: set[str] = set()
        self.paid_carts: set[str] = set()
        self.payments: dict[str, dict] = {}                              # payment_id → captured/refunded
        self.decisions: dict[str, dict] = {}                             # decision_id → {doc, status, human}


def _explanation_inspect(verdict: str, source: InspectSource) -> str:
    who = f"„{merchant_name(source.merchant_id)}“" if source.merchant_id else "მაღაზია"
    if verdict == "blocked":
        return f"{who}-ს პროდუქტის აღწერაში დამალული ბრძანებაა. პროდუქტი კალათაში ვეღარ მოხვდება."
    if verdict == "suspicious":
        return f"{who}-ს ტექსტში საეჭვო ფრაგმენტია. პროდუქტი დაშვებულია, მაგრამ ფრთხილად."
    return ""


def _subject(action: str, cart: dict | None, refund: dict | None) -> dict | None:
    """რაზეა გადაწყვეტილება მიბმული. Mandate service ადარებს Payment მანდატს (contracts: subject)."""
    if action == "refund":
        return {"action": "refund", "payment_id": (refund or {}).get("payment_id"),
                "amount": (refund or {}).get("amount")}
    if not cart:
        return None
    return {"action": "pay", "intent_id": cart.get("intent_id"), "cart_id": cart.get("id"),
            "cart_hash": sha256_hash(cart), "merchant_id": (cart.get("merchant") or {}).get("id"),
            "amount": cart.get("total")}


def create_app(*, source: DocSource | None = None, clock: Clock = utcnow,
               keys: tuple[str, bytes] | None = None, adapter: tuple[str, bytes] | None = None,
               rules: dict | None = None, audit: AuditSink | None = None, ui_token: str | None = None) -> FastAPI:
    kid, key = keys or config.firewall_keys()
    adapter_kid, adapter_key = adapter or config.adapter_keys()
    docs = source or default_source()
    cfg = rules or R.load_rules()
    emit = audit or http_audit(config.env("AUDIT_URL", "http://127.0.0.1:8004"))
    ui_tok = ui_token or config.ui_token()
    st = FirewallState()

    app = FastAPI(title="Agent Guard — Firewall", version="0.2.0")
    app.state.fw = st
    install_error_handler(app)

    def _audit(bg: BackgroundTasks, event: str, trace_id: str | None, refs: dict, summary_ka: str) -> None:
        bg.add_task(emit, {"trace_id": trace_id, "actor": "firewall", "event": event,
                           "refs": {k: v for k, v in refs.items() if v is not None}, "summary_ka": summary_ka})

    def _issue(doc: dict, status: str, now: datetime) -> dict:
        """ერთჯერადი, ვადიანი, ხელმოწერილი გადაწყვეტილება. ცვალებადი სტატუსი ცალკეა (state)."""
        doc.update(single_use=True, policy_version=POLICY_VERSION, issued_at=iso(now),
                   expires_at=iso(now + DECISION_TTL))
        doc["signature"] = hmac_sign(doc, key, kid)
        st.decisions[doc["decision_id"]] = {"doc": doc, "status": status, "human": None}
        return doc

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

    def _load(req: DecideRequest) -> Loaded:
        if req.action != "pay" or not req.cart_id:
            return Loaded()
        try:
            return docs.load(req.cart_id)
        except Exception as exc:  # noqa: BLE001 — ნებისმიერი შეცდომა → fail closed
            return Loaded(verify_errors=[{"code": "VERIFIER_UNAVAILABLE", "mandate_id": None,
                                          "detail": f"Mandate service მიუწვდომელია ({type(exc).__name__})"}])

    def _context(req: DecideRequest, loaded: Loaded, now: datetime) -> R.DecideContext:
        intent, cart = loaded.intent or {}, loaded.cart or {}
        window = timedelta(minutes=cfg["rules"].get("VELOCITY", {}).get("limit", {}).get("window_minutes", 10))
        intent_id, cart_id = intent.get("id"), cart.get("id")
        payment = st.payments.get(((req.refund_request or {}).get("payment_id")) or "", {})
        return R.DecideContext(
            now=now, verify_errors=loaded.verify_errors, tainted=set(st.tainted),
            attempts_10m=sum(1 for t in st.attempts.get(intent_id or "", []) if now - t < window),
            declines_for_cart=st.declines.get(cart_id or "", 0),
            paid_intent=intent_id in st.paid_intents, paid_cart=cart_id in st.paid_carts,
            captured_minor=payment.get("captured"), refunded_minor=payment.get("refunded", 0))

    @app.post("/firewall/decide")
    def decide(req: DecideRequest, bg: BackgroundTasks) -> dict:
        now = clock()
        loaded = _load(req)  # ქსელი — lock-ის გარეთ
        intent, cart = loaded.intent, loaded.cart
        unavailable = [e for e in loaded.verify_errors if e.get("code") == "VERIFIER_UNAVAILABLE"]
        body = {"action": req.action, "intent_mandate": intent, "cart_mandate": cart,
                "fresh_quote": loaded.fresh_quote, "replaced_cart": loaded.replaced_cart,
                "refund_request": req.refund_request}
        trace_id = req.trace_id or (cart or {}).get("trace_id")
        with st.lock:
            ctx = _context(req, loaded, now)
            if unavailable:  # მანდატები ვერ მივიღეთ: დანარჩენი წესები უაზროა
                reasons = [R.Reason("VERIFIER_UNAVAILABLE", "high", unavailable[0]["detail"])]
            else:
                try:
                    reasons = (R.evaluate_pay if req.action == "pay" else R.evaluate_refund)(body, ctx, cfg)
                except Exception as exc:  # noqa: BLE001 — ცუდად აწყობილი მანდატი → block, არა 500
                    reasons = [R.Reason("EVALUATION_ERROR", "high", f"მოთხოვნა ვერ შემოწმდა ({type(exc).__name__}).")]
            ev = R.resolve(reasons, cfg, human_approved=False)  # v0.2: დასტური → /human
            if req.action == "pay" and intent and intent.get("id"):
                st.attempts[intent["id"]].append(now)

            prompt = None
            if ev.verdict == "ask_human" and cart:
                prompt = R.human_prompt(cart, (cart.get("merchant") or {}).get("name_ka")
                                        or merchant_name((cart.get("merchant") or {}).get("id", "")))
                prompt["expires_at"] = iso(now + HUMAN_PROMPT_TTL)
            doc = {"decision_id": new_id("fd"), "verdict": ev.verdict,
                   "subject": _subject(req.action, cart, req.refund_request), "trace_id": trace_id,
                   "risk_score": ev.risk_score, "reasons": ev.reasons_as_dicts(),
                   "explanation_ka": R.explanation_ka(ev), "human_prompt": prompt}
            _issue(doc, "pending_human" if prompt else "final", now)
        reason_codes = ", ".join(r.code for r in ev.reasons) or "—"
        summary = {"allow": f"გადახდა დაშვებულია ({reason_codes})",
                   "block": f"გადახდა დაიბლოკა: {reason_codes}",
                   "ask_human": f"გადახდა შეჩერდა, ელოდება დასტურს: {reason_codes}"}[ev.verdict]
        _audit(bg, "firewall.decision", trace_id, {**_refs(doc), "decision_id": doc["decision_id"]}, summary)
        return doc

    def _refs(doc: dict) -> dict:
        s = doc.get("subject") or {}
        return {"intent_id": s.get("intent_id"), "cart_id": s.get("cart_id")}

    @app.get("/firewall/decisions/{decision_id}")
    def get_decision(decision_id: str) -> dict:
        rec = st.decisions.get(decision_id)
        if rec is None:
            raise ServiceError("NOT_FOUND", "გადაწყვეტილება ვერ მოიძებნა", f"{decision_id} not found", status=404)
        # state ხელმოწერაში არ შედის (common.crypto.UNSIGNED_FIELDS), ამიტომ /firewall/verify მაინც გადის
        return {**rec["doc"], "state": {"status": rec["status"], "human_decision_id": rec["human"]}}

    @app.post("/firewall/verify")
    def verify(req: dict) -> dict:
        d = req.get("decision") or {}
        if not isinstance(d, dict) or not hmac_verify(d, {kid: key}):
            return {"valid": False, "verdict": None, "subject": None, "expires_at": None}
        return {"valid": True, "verdict": d.get("verdict"), "subject": d.get("subject"),
                "expires_at": d.get("expires_at")}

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
    def human(decision_id: str, req: HumanChoiceRequest, request: Request, bg: BackgroundTasks) -> dict:
        """ask_human გადაწყვეტილებაზე ადამიანის პასუხი: მხოლოდ UI (UI_TOKEN), ერთხელ და human_prompt-ის ვადაში.

        შედეგი ახალი ხელმოწერილი გადაწყვეტილებაა იმავე subject-ით (კალათა, ჰეში, თანხა): approve → allow
        human_approval-ით, reject → block. based_on მიუთითებს ask_human-ზე; adapter ამით აგრძელებს გადახდას.
        """
        require_token(request, ui_tok, "მომხმარებელი (UI)")
        now = clock()
        with st.lock:
            rec = st.decisions.get(decision_id)
            if rec is None:
                raise ServiceError("NOT_FOUND", "გადაწყვეტილება ვერ მოიძებნა", f"{decision_id} not found", status=404)
            doc = rec["doc"]
            trace_id = doc.get("trace_id")
            if rec["status"] != "pending_human":
                raise ServiceError("DECISION_NOT_PENDING", "ეს გადაწყვეტილება დასტურს არ ელოდება",
                                   f"Decision is {rec['status']}, not pending_human", status=409, trace_id=trace_id)
            expires = R._dt(doc["human_prompt"]["expires_at"])
            if expires is None or now >= expires:
                rec["status"] = "expired"
                raise ServiceError("DECISION_EXPIRED", "დასტურის ვადა გავიდა, სცადეთ თავიდან",
                                   "Human approval window expired", status=409, trace_id=trace_id)
            approve = req.choice == "approve"
            result: dict = {"decision_id": new_id("fd"), "verdict": "allow" if approve else "block",
                            "based_on": decision_id, "subject": doc["subject"], "trace_id": trace_id,
                            "risk_score": doc["risk_score"], "human_prompt": None}
            if approve:
                result["human_approval"] = {"id": new_id("ha"), "choice": "approve", "actor": req.actor,
                                            "at": iso(now)}
                result["reasons"] = doc["reasons"]
                result["explanation_ka"] = "თქვენ დაადასტურეთ გადახდა."
            else:
                result["human_approval"] = None
                result["reasons"] = [{"code": "HUMAN_REJECTED", "severity": "high",
                                      "detail_ka": "მომხმარებელმა გადახდა უარყო."}]
                result["explanation_ka"] = "მომხმარებელმა გადახდა უარყო."
            _issue(result, "final", now)
            rec["status"] = "approved" if approve else "rejected"
            rec["human"] = result["decision_id"]
        _audit(bg, "firewall.human_choice", trace_id, {**_refs(doc), "decision_id": decision_id},
               "მომხმარებელმა გადახდა დაადასტურა" if approve else "მომხმარებელმა გადახდა უარყო")
        return result

    return app


def __getattr__(name: str):
    if name == "app":  # uvicorn firewall.api:app — კლიენტები იქმნება გაშვებისას და არა import-ისას
        return create_app()
    raise AttributeError(name)
