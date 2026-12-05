"""Mandate service-ის გარე დამოკიდებულებები: მაღაზიის quote და Firewall-ის გადაწყვეტილება.

ორივე სანდო არხით მოდის (MCP სერვისული ზარი და Firewall-ის verify endpoint), არასოდეს აგენტისგან.
ტესტებში ჩანაცვლდება ყალბი ობიექტებით.
"""
from typing import Protocol

import httpx

from common.http import HttpClient
from common.quotes import TIMEOUT_S, McpQuoteSource, QuoteSource, Unavailable

from .models import VerifiedDecision

__all__ = ["TIMEOUT_S", "DecisionVerifier", "HttpDecisionVerifier", "McpQuoteSource", "QuoteSource",
           "Unavailable"]


class DecisionVerifier(Protocol):
    def verify(self, decision_id: str) -> VerifiedDecision:
        """Firewall-ის გადაწყვეტილება, ხელმოწერა შემოწმებულია Firewall-ის მიერ. Unavailable, თუ არ პასუხობს."""
        ...


class HttpDecisionVerifier:
    """GET /firewall/decisions/{id} → POST /firewall/verify {decision}. timeout client-ზეა (TIMEOUT_S)."""

    def __init__(self, client: HttpClient):
        self.client = client

    def verify(self, decision_id: str) -> VerifiedDecision:
        try:
            r = self.client.get(f"/firewall/decisions/{decision_id}")
            if r.status_code == 404:
                return VerifiedDecision(decision_id=decision_id, valid=False)
            r.raise_for_status()
            decision = r.json()
            v = self.client.post("/firewall/verify", json={"decision": decision})
            v.raise_for_status()
        except httpx.HTTPError as exc:
            raise Unavailable(f"firewall: {exc}") from exc
        body = v.json()
        if not body.get("valid"):
            return VerifiedDecision(decision_id=decision_id, valid=False)
        # verify-მ ხელმოწერა დაადასტურა, ამიტომ decision-ის ველებსაც ვენდობით
        approval = decision.get("human_approval") or {}
        return VerifiedDecision(
            decision_id=decision.get("decision_id", decision_id), valid=True, verdict=body.get("verdict"),
            subject=body.get("subject"), expires_at=body.get("expires_at"), human_approval_id=approval.get("id"),
        )
