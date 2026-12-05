"""Mandate service-ის გარე დამოკიდებულებები: მაღაზიის quote და Firewall-ის გადაწყვეტილება.

ორივე სანდო არხით მოდის (MCP სერვისული ზარი და Firewall-ის verify endpoint), არასოდეს აგენტისგან.
ტესტებში ჩანაცვლდება ყალბი ობიექტებით.
"""
import asyncio
import json
from typing import Any, Protocol

import httpx

from common.http import HttpClient

from .models import VerifiedDecision

TIMEOUT_S = 3.0


class Unavailable(Exception):
    """დამოკიდებულება არ პასუხობს. Mandate service ამ დროს fail-closed მუშაობს."""


class QuoteSource(Protocol):
    def get_quote(self, merchant_id: str, quote_id: str) -> dict | None:
        """მაღაზიის quote ან None, თუ ასეთი არ არსებობს. Unavailable, თუ მაღაზია არ პასუხობს."""
        ...


class DecisionVerifier(Protocol):
    def verify(self, decision_id: str) -> VerifiedDecision:
        """Firewall-ის გადაწყვეტილება, ხელმოწერა შემოწმებულია Firewall-ის მიერ. Unavailable, თუ არ პასუხობს."""
        ...


# ---------- რეალური იმპლემენტაციები ----------

def _unwrap(structured: Any) -> Any:
    if isinstance(structured, dict) and set(structured) == {"result"}:
        return structured["result"]
    return structured


class McpQuoteSource:
    """get_quote მაღაზიის MCP სერვერიდან. targets: merchant_id → URL (ან ტესტებში MCPServer ობიექტი)."""

    def __init__(self, targets: dict[str, Any], timeout_s: float = TIMEOUT_S):
        self.targets, self.timeout_s = targets, timeout_s

    async def _call(self, merchant_id: str, quote_id: str) -> dict | None:
        from mcp.client.client import Client

        async with Client(self.targets[merchant_id]) as c:
            r = await c.call_tool("get_quote", {"quote_id": quote_id})
        if r.is_error:
            return None
        if r.structured_content is not None:
            return _unwrap(r.structured_content)
        return json.loads("".join(getattr(b, "text", "") for b in r.content))

    def get_quote(self, merchant_id: str, quote_id: str) -> dict | None:
        if merchant_id not in self.targets:
            return None
        try:
            # FastAPI-ის sync endpoint-ი threadpool-ში მუშაობს, იქ event loop არ არის.
            return asyncio.run(asyncio.wait_for(self._call(merchant_id, quote_id), self.timeout_s))
        except (TimeoutError, OSError, httpx.HTTPError) as exc:
            raise Unavailable(f"{merchant_id}: {exc}") from exc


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
