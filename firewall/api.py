"""Agent Firewall — სტაბი v0.2 (პორტი 8002). მფლობელი: წევრი 2.

ჩონჩხი, რომ Mandate service-მა, adapter-მა და აგენტმა v0.2-ის ფორმებით იმუშაონ. წესებს არ ამოწმებს:
/decide აბრუნებს FIREWALL_STUB_VERDICT-ს (ნაგულისხმევად allow), მაგრამ გადაწყვეტილება უკვე
ხელმოწერილია fw-k1-ით, აქვს `subject` (კალათის hash, თანხა, მაღაზია), `single_use` და ვადა.

TODO (წევრი 2): წესები contracts/firewall_rules.json-დან, injection დეტექტორი, კალათის პროდუქტების
ხელახალი get_product + inspect, ახალი ფასი get_quote-ით, საკუთარი ისტორია trace_id-ით,
POST /firewall/outcomes, audit ჩანაწერები.
"""
from datetime import timedelta

import httpx
from fastapi import FastAPI, Request

from common import config
from common.auth import require_token
from common.clock import Clock, iso, utcnow
from common.crypto import hmac_sign, hmac_verify, sha256_hash
from common.errors import ServiceError, install_error_handler
from common.http import HttpClient
from common.ids import new_id

POLICY_VERSION = "stub-0.2"
DECISION_TTL = timedelta(minutes=10)


def create_app(mandate: HttpClient | None = None, *, kid: str | None = None, key: bytes | None = None,
               verdict: str | None = None, ui_token: str | None = None, clock: Clock = utcnow) -> FastAPI:
    if kid is None or key is None:
        kid, key = config.firewall_keys()
    mandate = mandate or httpx.Client(base_url=config.env("MANDATE_URL", "http://127.0.0.1:8001"), timeout=3.0)
    stub_verdict = verdict or config.env("FIREWALL_STUB_VERDICT", "allow")
    ui_tok = ui_token or config.ui_token()
    app = FastAPI(title="Agent Guard — Firewall (stub v0.2)", version="0.2.0-stub")
    install_error_handler(app)
    decisions: dict[str, dict] = {}
    app.state.decisions = decisions

    def sign_and_store(d: dict) -> dict:
        d["signature"] = hmac_sign(d, key, kid)
        decisions[d["decision_id"]] = d
        return d

    def base(subject: dict, verdict_: str, **extra) -> dict:
        now = clock()
        return {"decision_id": new_id("fd"), "verdict": verdict_, "subject": subject, **extra,
                "single_use": True, "policy_version": POLICY_VERSION, "issued_at": iso(now),
                "expires_at": iso(now + DECISION_TTL)}

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "firewall", "stub": True, "verdict": stub_verdict}

    @app.post("/firewall/inspect")
    def inspect(req: dict) -> dict:
        return {"decision_id": new_id("fd"), "verdict": "clean", "findings": [],
                "sanitized_content": req.get("content", {}), "explanation_ka": "", "policy_version": POLICY_VERSION}

    @app.post("/firewall/decide")
    def decide(req: dict) -> dict:
        if req.get("action") != "pay":
            raise ServiceError("NOT_IMPLEMENTED", "სტაბი მხოლოდ გადახდას ამოწმებს", "stub supports action=pay only")
        r = mandate.get(f"/mandates/{req['cart_id']}")
        if r.status_code != 200:
            raise ServiceError("CART_NOT_FOUND", "კალათა ვერ მოიძებნა", "cart not found", status=404)
        cart = r.json()
        subject = {"action": "pay", "intent_id": cart["intent_id"], "cart_id": cart["id"],
                   "cart_hash": sha256_hash(cart), "merchant_id": cart["merchant"]["id"], "amount": cart["total"]}
        extra: dict = {"risk_score": 0.0, "reasons": [], "explanation_ka": "კალათა მანდატს შეესაბამება (სტაბი)."}
        if stub_verdict == "ask_human":
            total = cart["total"]["amount_minor"] / 100
            extra.update(reasons=[{"code": "STUB_ASK_HUMAN", "severity": "medium",
                                   "detail_ka": "სტაბი დასტურს ითხოვს."}],
                         explanation_ka="გჭირდებათ თქვენი დასტური.",
                         human_prompt={"title_ka": f"დაადასტურეთ {total:g}₾ გადახდა?",
                                       "body_ka": f"{cart['items'][0]['title_ka']}, {cart['merchant']['name_ka']}.",
                                       "options": ["approve", "reject"]})
        return sign_and_store(base(subject, stub_verdict, **extra))

    @app.post("/firewall/decisions/{decision_id}/human")
    def human(decision_id: str, req: dict, request: Request) -> dict:
        require_token(request, ui_tok, "მომხმარებელი (UI)")
        prev = decisions.get(decision_id)
        if prev is None or prev["verdict"] != "ask_human":
            raise ServiceError("NOT_ASK_HUMAN", "ეს გადაწყვეტილება დასტურს არ ელოდება",
                               "decision is not ask_human", status=409)
        if req.get("choice") == "approve":
            approval = {"id": new_id("ha"), "choice": "approve", "at": iso(clock())}
            return sign_and_store(base(prev["subject"], "allow", based_on=decision_id, human_approval=approval))
        return sign_and_store(base(prev["subject"], "block", based_on=decision_id,
                                   reasons=[{"code": "HUMAN_REJECTED", "severity": "high",
                                             "detail_ka": "მომხმარებელმა უარყო."}]))

    @app.get("/firewall/decisions/{decision_id}")
    def get_decision(decision_id: str) -> dict:
        if decision_id not in decisions:
            raise ServiceError("NOT_FOUND", "გადაწყვეტილება ვერ მოიძებნა", "decision not found", status=404)
        return decisions[decision_id]

    @app.post("/firewall/verify")
    def verify(req: dict) -> dict:
        d = req.get("decision") or {}
        ok = isinstance(d, dict) and hmac_verify(d, {kid: key})
        if not ok:
            return {"valid": False, "verdict": None, "subject": None, "expires_at": None}
        return {"valid": True, "verdict": d["verdict"], "subject": d["subject"], "expires_at": d["expires_at"]}

    return app


def __getattr__(name: str):
    if name == "app":
        return create_app()
    raise AttributeError(name)
