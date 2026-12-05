"""Mandate service HTTP API v0.2 (პორტი 8001).

გაშვება: uvicorn mandate.api:app --port 8001

ვინ რას იძახებს:
- აგენტი: POST /mandates/intents, POST /mandates/carts, GET /mandates/{id}
- UI (UI_TOKEN, X-Actor: human): approve, revoke
- adapter (SERVICE_TOKEN): funding, payments, payments/{id}/outcome
- Firewall, adapter: POST /mandates/verify
"""
from typing import Any, Callable, TypeVar

import httpx
from fastapi import FastAPI, Header, Request

from common import config
from common.auth import require_token
from common.errors import install_error_handler
from common.merchants import merchant_urls

from .models import (
    ApproveIntentRequest, CartRequest, CartResult, FundingRequest, PaymentOutcomeRequest, PaymentRequest,
    ProposeIntentRequest, VerifyRequest, VerifyResult,
)
from .ports import TIMEOUT_S, HttpDecisionVerifier, McpQuoteSource
from .service import MandateService

T = TypeVar("T")


def default_service() -> MandateService:
    kid, key = config.mandate_keys()
    return MandateService(
        kid, key, McpQuoteSource(merchant_urls()),
        HttpDecisionVerifier(httpx.Client(base_url=config.env("FIREWALL_URL", "http://127.0.0.1:8002"),
                                          timeout=TIMEOUT_S)),
        preauth_mode=config.preauth_mode(),
    )


def create_app(service: MandateService | None = None, *, ui_token: str | None = None,
               service_token: str | None = None) -> FastAPI:
    svc = service or default_service()
    ui_tok = ui_token or config.ui_token()
    svc_tok = service_token or config.service_token()
    app = FastAPI(title="Agent Guard — Mandate service", version="0.2.0")
    app.state.service = svc
    install_error_handler(app)
    # Idempotency-Key: იგივე გასაღები იგივე endpoint-ზე = იგივე პასუხი
    idem: dict[tuple[str, str], Any] = {}

    def once(request: Request, key: str | None, fn: Callable[[], T]) -> T:
        if not key:
            return fn()
        slot = (request.url.path, key)
        if slot not in idem:
            idem[slot] = fn()
        return idem[slot]

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "mandate", "version": "0.2", "kid": svc.kid, "preauth_mode": svc.preauth_mode}

    @app.post("/mandates/intents", status_code=201)
    def propose_intent(req: ProposeIntentRequest, request: Request,
                       idempotency_key: str | None = Header(default=None)) -> dict:
        return once(request, idempotency_key, lambda: svc.propose_intent(req))

    @app.post("/mandates/intents/{intent_id}/approve")
    def approve_intent(intent_id: str, request: Request, req: ApproveIntentRequest | None = None) -> dict:
        require_token(request, ui_tok, "მომხმარებელი (UI)")
        return svc.approve_intent(intent_id, (req or ApproveIntentRequest()).method)

    @app.post("/mandates/intents/{intent_id}/funding")
    def set_funding(intent_id: str, req: FundingRequest, request: Request) -> dict:
        require_token(request, svc_tok, "Payment adapter")
        return svc.set_funding(intent_id, req.status, req.hold_id)

    @app.post("/mandates/carts")
    def create_cart(req: CartRequest, request: Request,
                    idempotency_key: str | None = Header(default=None)) -> CartResult:
        return once(request, idempotency_key, lambda: svc.create_cart(req))

    @app.post("/mandates/payments", status_code=201)
    def create_payment(req: PaymentRequest, request: Request) -> dict:
        require_token(request, svc_tok, "Payment adapter")
        return svc.create_payment(req)  # თავად idempotent-ია cart_id + decision_id-ით

    @app.post("/mandates/payments/{pm_id}/outcome")
    def payment_outcome(pm_id: str, req: PaymentOutcomeRequest, request: Request) -> dict:
        require_token(request, svc_tok, "Payment adapter")
        return svc.payment_outcome(pm_id, req.status)

    @app.post("/mandates/verify")
    def verify(req: VerifyRequest) -> VerifyResult:
        return svc.verify(req.mandate)

    @app.post("/mandates/{mandate_id}/revoke")
    def revoke(mandate_id: str, request: Request) -> dict:
        require_token(request, ui_tok, "მომხმარებელი (UI)")
        return svc.revoke(mandate_id)

    @app.get("/mandates/{mandate_id}")
    def get_mandate(mandate_id: str) -> dict:
        return svc.get(mandate_id)

    return app


def __getattr__(name: str):
    # `uvicorn mandate.api:app` — აპი იქმნება მხოლოდ მოთხოვნისას, რომ იმპორტმა (ტესტები) კავშირები არ გახსნას
    if name == "app":
        return create_app()
    raise AttributeError(name)
