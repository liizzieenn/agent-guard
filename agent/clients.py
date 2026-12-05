"""აგენტის კავშირები: მაღაზიები (MCP) და Agent Guard სერვისები (HTTP)."""
import json
from typing import Any

import httpx

from mcp.client.client import Client


class ToolError(Exception):
    """tool-ის შეცდომა, რომელიც LLM-ს is_error tool_result-ად უბრუნდება."""


def _unwrap(structured: Any) -> Any:
    if isinstance(structured, dict) and set(structured) == {"result"}:
        return structured["result"]
    return structured


class Merchants:
    """merchant_id → MCP სერვერი (URL ან, ტესტებში, MCPServer ობიექტი)."""

    def __init__(self, targets: dict[str, Any], names: dict[str, str] | None = None):
        self.targets = targets
        self.names = names or {}

    @property
    def ids(self) -> list[str]:
        return list(self.targets)

    async def call(self, merchant_id: str, tool: str, args: dict) -> Any:
        if merchant_id not in self.targets:
            raise ToolError(f"unknown merchant {merchant_id}")
        async with Client(self.targets[merchant_id]) as c:
            r = await c.call_tool(tool, args)
        if r.is_error:
            text = r.content[0].text if r.content else "error"
            raise ToolError(f"{merchant_id}.{tool}: {text}")
        if r.structured_content is not None:
            return _unwrap(r.structured_content)
        text = "".join(getattr(c, "text", "") for c in r.content)
        try:
            return json.loads(text)
        except ValueError:
            return text


def _json(r: httpx.Response) -> dict:
    body = r.json()
    if r.status_code >= 400:
        err = body.get("error", {}) if isinstance(body, dict) else {}
        raise ToolError(f"{err.get('code', r.status_code)}: {err.get('message_ka') or err.get('message_en') or body}")
    return body


class Guard:
    """Mandate service, Firewall და Payment adapter. ნებისმიერი httpx.Client-ის მსგავსი (TestClient-იც)."""

    def __init__(self, mandate: httpx.Client, firewall: httpx.Client, payment: httpx.Client):
        self.mandate, self.firewall, self.payment = mandate, firewall, payment

    # Mandate
    def propose_intent(self, body: dict) -> dict:
        return _json(self.mandate.post("/mandates/intents", json=body))

    def approve_intent(self, intent_id: str) -> dict:
        return _json(self.mandate.post(f"/mandates/intents/{intent_id}/approve", json={"method": "ui_click"}))

    def create_cart(self, body: dict) -> dict:
        return _json(self.mandate.post("/mandates/carts", json=body))

    def decide_cart(self, cart_id: str, choice: str) -> dict:
        return _json(self.mandate.post(f"/mandates/carts/{cart_id}/human", json={"choice": choice}))

    def create_payment_mandate(self, cart_id: str, decision_id: str) -> dict:
        return _json(self.mandate.post("/mandates/payments",
                                       json={"cart_id": cart_id, "firewall_decision_id": decision_id}))

    # Firewall
    def inspect(self, body: dict) -> dict:
        return _json(self.firewall.post("/firewall/inspect", json=body))

    def decide(self, body: dict) -> dict:
        return _json(self.firewall.post("/firewall/decide", json=body))

    def human_choice(self, decision_id: str, choice: str) -> dict:
        return _json(self.firewall.post(f"/firewall/decisions/{decision_id}/human", json={"choice": choice}))

    # Payment
    def pay(self, payment_mandate: dict) -> dict:
        return _json(self.payment.post("/payments", json={"payment_mandate": payment_mandate}))
