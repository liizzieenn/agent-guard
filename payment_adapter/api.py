"""Payment adapter — სტაბი (პორტი 8003). მფლობელი: წევრი 3.

TBC_MODE=mock (ნაგულისხმევი) | sandbox. რეალური ფული და გასაღებები აკრძალულია.
TODO (წევრი 3): POST /payments (payment mandate → /mandates/verify → /firewall/decide → TBC ან mock),
GET /payments/{id}, POST /tbc/callback (body მხოლოდ {PaymentId} → ყოველთვის GET status),
POST /refunds, mock_rules.json, merchant_payment_event, audit.
"""
import os

from fastapi import FastAPI

from common.ids import new_id

app = FastAPI(title="Agent Guard — Payment adapter (stub)", version="0.0.1")
TBC_MODE = os.getenv("TBC_MODE", "mock")


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "payment_adapter", "tbc_mode": TBC_MODE, "stub": True}


@app.post("/payments", status_code=201)
def create_payment(req: dict) -> dict:
    pm = req.get("payment_mandate", {})
    return {"payment_id": new_id("pay"), "status": "succeeded", "mode": "mock", "stub": True,
            "payment_mandate_id": pm.get("id"), "amount": pm.get("amount")}
