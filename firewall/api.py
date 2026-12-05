"""Agent Firewall — სტაბი (პორტი 8002). მფლობელი: წევრი 2.

ეს მხოლოდ ჩონჩხია, რომ აგენტი და გადახდა დაუკავშირდეს. ყველაფერს `allow`-ს აბრუნებს.
TODO (წევრი 2): წესები contracts/firewall_rules.json-დან, injection დეტექტორი (prep/attacks.md),
HMAC ხელმოწერა FIREWALL_HMAC_KEY-ით, /firewall/decisions/{id}/human, audit ჩანაწერები.
შენიშვნა: Firewall მანდატებს ამოწმებს Mandate service-ის POST /mandates/verify-ით და
cart.human_approval_id-ს ითვალისწინებს (ადამიანმა ეს კონკრეტული კალათა უკვე დაადასტურა).
"""
from fastapi import FastAPI

from common.clock import iso, utcnow
from common.ids import new_id

app = FastAPI(title="Agent Guard — Firewall (stub)", version="0.0.1")
POLICY_VERSION = "stub"


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "firewall", "stub": True}


@app.post("/firewall/inspect")
def inspect(req: dict) -> dict:
    return {"decision_id": new_id("fd"), "verdict": "clean", "findings": [],
            "sanitized_content": req.get("content", {}), "explanation_ka": "", "policy_version": POLICY_VERSION}


@app.post("/firewall/decide")
def decide(req: dict) -> dict:
    return {"decision_id": new_id("fd"), "verdict": "allow", "risk_score": 0.0, "reasons": [],
            "explanation_ka": "", "human_prompt": None, "policy_version": POLICY_VERSION,
            "issued_at": iso(utcnow()), "signature": None}


@app.post("/firewall/decisions/{decision_id}/human")
def human(decision_id: str, req: dict) -> dict:
    return {"decision_id": decision_id, "choice": req.get("choice"), "human_approval_id": new_id("ha")}
