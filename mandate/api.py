"""Mandate service HTTP API (პორტი 8001).

გაშვება: uvicorn mandate.api:app --port 8001
"""
from fastapi import FastAPI

from common.config import mandate_keys
from common.errors import ServiceError, install_error_handler

from .models import (
    ApproveIntentRequest, CartRequest, CartResult, HumanCartDecision, PaymentRequest,
    ProposeIntentRequest, VerifyRequest, VerifyResult,
)
from .service import MandateService


def create_app(service: MandateService | None = None) -> FastAPI:
    if service is None:
        kid, key = mandate_keys()
        service = MandateService(kid, key)
    app = FastAPI(title="Agent Guard — Mandate service", version="0.1.0")
    app.state.service = service
    install_error_handler(app)
    svc = service

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "mandate", "kid": svc.kid}

    @app.post("/mandates/intents", status_code=201)
    def propose_intent(req: ProposeIntentRequest) -> dict:
        return svc.propose_intent(req)

    @app.post("/mandates/intents/{intent_id}/approve")
    def approve_intent(intent_id: str, req: ApproveIntentRequest | None = None) -> dict:
        return svc.approve_intent(intent_id, (req or ApproveIntentRequest()).method)

    @app.post("/mandates/intents/{intent_id}/revoke")
    def revoke_intent(intent_id: str) -> dict:
        return svc.revoke_intent(intent_id)

    @app.post("/mandates/carts")
    def create_cart(req: CartRequest) -> CartResult:
        return svc.create_cart(req)

    @app.post("/mandates/carts/{cart_id}/human")
    def decide_cart(cart_id: str, req: HumanCartDecision) -> CartResult:
        return svc.decide_cart(cart_id, req.choice)

    @app.post("/mandates/payments", status_code=201)
    def create_payment(req: PaymentRequest) -> dict:
        return svc.create_payment(req)

    @app.post("/mandates/verify")
    def verify(req: VerifyRequest) -> VerifyResult:
        if req.mandate is not None:
            return svc.verify_mandate(req.mandate)
        if req.intent is not None and req.cart is not None:
            return svc.verify_chain(req.intent, req.cart, req.payment)
        raise ServiceError("BAD_REQUEST", "გადმოეცით mandate ან intent+cart",
                           "Provide mandate, or intent and cart", status=422)

    @app.get("/mandates/{mandate_id}")
    def get_mandate(mandate_id: str) -> dict:
        return {"mandate": svc.get(mandate_id), "state": svc.state(mandate_id)}

    return app


app = create_app()
