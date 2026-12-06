"""აგენტის კავშირები: მაღაზიები (MCP) და Agent Guard სერვისები (HTTP)."""
import json
from datetime import datetime
from typing import Any

import httpx
from mcp.client.client import Client

from common import config
from common.auth import human_headers
from common.http import HttpClient
from common.merchants import order_endpoint, site_url


class ToolError(Exception):
    """tool-ის შეცდომა, რომელიც LLM-ს is_error tool_result-ად უბრუნდება."""


def _unwrap(structured: Any) -> Any:
    if isinstance(structured, dict) and set(structured) == {"result"}:
        return structured["result"]
    return structured


class Merchants:
    """merchant_id → MCP სერვერი (URL ან, ტესტებში, MCPServer ობიექტი)."""

    def __init__(self, targets: dict[str, Any], names: dict[str, str] | None = None,
                 invoice_transport: httpx.AsyncBaseTransport | None = None):
        self.targets = targets
        self.names = names or {}
        self.invoice_transport = invoice_transport

    @property
    def ids(self) -> list[str]:
        return list(self.targets)

    async def call(self, merchant_id: str, tool: str, args: dict) -> Any:
        if merchant_id not in self.targets:
            raise ToolError(f"unknown merchant {merchant_id}")
        async with Client(self.targets[merchant_id]) as c:
            r = await c.call_tool(tool, args)
        if r.is_error:
            text = getattr(r.content[0], "text", "error") if r.content else "error"
            raise ToolError(f"{merchant_id}.{tool}: {text}")
        if r.structured_content is not None:
            return _unwrap(r.structured_content)
        text = "".join(getattr(c, "text", "") for c in r.content)
        try:
            return json.loads(text)
        except ValueError:
            return text

    async def fetch_invoice(self, merchant_id: str, account: str, order_id: int) -> str:
        """„ყველაფერი“ მაღაზიის ინვოისი წაიკითხოს მხოლოდ მისი სესიით; HTML LLM-ს არ უბრუნდება."""
        base_url = site_url(merchant_id)
        path = order_endpoint(merchant_id, "invoice_path", order_id)
        if not path or not base_url:
            raise ToolError("ამ მაღაზიას ინვოისის ჩამოტვირთვის მხარდაჭერა არ აქვს.")
        try:
            async with httpx.AsyncClient(base_url=base_url, timeout=5.0,
                                         transport=self.invoice_transport) as client:
                response = await client.get(
                    path,
                    headers={"Cookie": f"store_session={account}"},
                )
        except httpx.HTTPError as exc:
            raise ToolError(f"ინვოისის სერვისი მიუწვდომელია ({type(exc).__name__}).") from None
        if response.status_code == 401:
            raise ToolError("მაღაზიის სესია ამოიწურა; დააკავშირეთ ანგარიში ხელახლა.")
        if not 200 <= response.status_code < 300:
            raise ToolError(f"მაღაზიამ ინვოისი ვერ მოგვაწოდა (HTTP {response.status_code}).")
        if "text/html" not in response.headers.get("content-type", "").lower():
            raise ToolError("მაღაზიამ ინვოისის ნაცვლად არასწორი ფორმატი დააბრუნა.")
        if len(response.content) > 1_000_000:
            raise ToolError("ინვოისის ფაილი ჩამოსატვირთად ზედმეტად დიდია.")
        return response.text


    async def order_options(self, merchant_id: str, account: str, order_id: int) -> dict:
        """Only vendor action flags; never forward their raw order or customer information to the model."""
        path = order_endpoint(merchant_id, "order_path", order_id)
        base = site_url(merchant_id)
        if not path or not base:
            raise ToolError("ამ მაღაზიის შეკვეთის სტატუსის ინტეგრაცია არ გვაქვს.")
        try:
            async with httpx.AsyncClient(base_url=base, timeout=5.0, transport=self.invoice_transport) as client:
                response = await client.get(path, headers={"Cookie": f"store_session={account}"})
                if response.status_code == 401:
                    raise ToolError("მაღაზიის სესია ამოიწურა; დააკავშირეთ ანგარიში ხელახლა.")
                if response.status_code == 404:
                    raise ToolError("მაღაზიაში ამ ანგარიშის შეკვეთა ვერ მოიძებნა.")
                response.raise_for_status()
                data = response.json()["order"]
                if not isinstance(data, dict) or data.get("id") != order_id:
                    raise ValueError("order reference mismatch")
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise ToolError("შეკვეთის მიმდინარე პირობები მაღაზიიდან ვერ დადასტურდა.") from None
        valid_status = {"awaiting_payment", "new", "confirmed", "shipped", "delivering", "delivered", "cancelled"}
        status = data.get("status")
        deadline = data.get("refund_deadline")
        try:
            deadline = datetime.fromisoformat(deadline).isoformat() if isinstance(deadline, str) else None
        except ValueError:
            deadline = None
        return {"status": status if isinstance(status, str) and status in valid_status else "unknown",
                "can_cancel": data.get("can_cancel") is True,
                "can_request_refund": data.get("can_request_refund") is True, "refund_deadline": deadline}


def _json(r: Any) -> dict:
    body = r.json()
    if r.status_code >= 400:
        err = body.get("error", {}) if isinstance(body, dict) else {}
        raise ToolError(f"{err.get('code', r.status_code)}: {err.get('message_ka') or err.get('message_en') or body}")
    return body


class Guard:
    """Mandate service, Firewall და Payment adapter. ნებისმიერი httpx.Client-ის მსგავსი (TestClient-იც).

    ui_token: ადამიანის ქმედებებისთვის (intent-ის დასტური, ask_human-ის პასუხი). ამ მეთოდებს მხოლოდ UI
    იძახებს; LLM-ის tool-ებს მათთან წვდომა არ აქვთ.
    """

    def __init__(self, mandate: HttpClient, firewall: HttpClient, payment: HttpClient,
                 ui_token: str | None = None):
        self.mandate, self.firewall, self.payment = mandate, firewall, payment
        self._human = human_headers(ui_token or config.ui_token())

    # Mandate
    def propose_intent(self, body: dict) -> dict:
        return _json(self.mandate.post("/mandates/intents", json=body))

    def approve_intent(self, intent_id: str, *, method: str = "ui_click") -> dict:  # trusted UI only
        return _json(self.mandate.post(f"/mandates/intents/{intent_id}/approve", json={"method": method},
                                       headers=self._human))

    def revoke(self, mandate_id: str, missing_ok: bool = False) -> dict | None:  # მხოლოდ UI (მისამართის შეცვლა)
        r = self.mandate.post(f"/mandates/{mandate_id}/revoke", headers=self._human)
        if missing_ok and r.status_code in (404, 409):  # სერვისის გადატვირთვის შემდეგ უცნობია, ან უკვე დასრულდა
            return None
        return _json(r)

    def get_mandate(self, mandate_id: str) -> dict:
        return _json(self.mandate.get(f"/mandates/{mandate_id}"))

    def verify_mandate(self, doc: dict) -> dict:  # UI-ის „ჩემი მანდატები": ხელმოწერა, ვადა, სტატუსი
        return _json(self.mandate.post("/mandates/verify", json={"mandate": doc}))

    def create_cart(self, intent_id: str, merchant_id: str, quote_id: str, replaces_cart_id: str | None = None) -> dict:
        body = {"intent_id": intent_id, "merchant_id": merchant_id, "quote_id": quote_id}
        if replaces_cart_id:
            body["replaces_cart_id"] = replaces_cart_id
        return _json(self.mandate.post("/mandates/carts", json=body))

    # Firewall
    def inspect(self, body: dict) -> dict:
        return _json(self.firewall.post("/firewall/inspect", json=body))

    def human_choice(self, decision_id: str, choice: str) -> dict:  # მხოლოდ UI
        return _json(self.firewall.post(f"/firewall/decisions/{decision_id}/human",
                                        json={"choice": choice, "actor": "human"}, headers=self._human))

    # Payment adapter
    def create_hold(self, intent_id: str) -> dict:  # UI, intent-ის დასტურის შემდეგ
        return _json(self.payment.post("/holds", json={"intent_id": intent_id},
                                       headers={"Idempotency-Key": intent_id}))

    def hold_status(self, intent_id: str) -> dict:  # adapter ბანკს ეკითხება და Mandate-ს აცნობებს
        return _json(self.payment.get(f"/holds/{intent_id}"))

    def release_hold(self, intent_id: str) -> dict | None:  # UI: გაუქმებული მიზნის დაბლოკილი თანხა
        r = self.payment.post(f"/holds/{intent_id}/release")
        return None if r.status_code == 404 else _json(r)

    def pay(self, cart_id: str, checkout: dict | None = None) -> dict:
        """checkout (ნამდვილი მაღაზია): {"account": მაღაზიის სესია, "card": ბარათი}. LLM-ს არასოდეს ეჩვენება."""
        body: dict = {"cart_id": cart_id}
        if checkout:
            body["checkout"] = checkout
        return _json(self.payment.post("/payments", json=body, headers={"Idempotency-Key": cart_id}))

    def resume_payment(self, payment_id: str, decision_id: str) -> dict:  # მხოლოდ UI
        return _json(self.payment.post(f"/payments/{payment_id}/resume", json={"decision_id": decision_id}))

    def cancel_store_order(self, payment_id: str, account: str) -> dict:
        return _json(self.payment.post(f"/payments/{payment_id}/cancel-order",
                                       json={"account": account}, headers=self._human))

    def submit_devnet_proof(self, payment_id: str, signature: str) -> dict:
        return _json(self.payment.post(f"/payments/{payment_id}/devnet-proof",
                                       json={"signature": signature}, headers=self._human))

    def payment_status(self, payment_id: str) -> dict:
        return _json(self.payment.get(f"/payments/{payment_id}"))

    def refund(self, payment_id: str, amount: dict, reason_code: str, checkout: dict | None = None) -> dict:
        """თანხის დაბრუნება: adapter ჯერ Firewall-ს ეკითხება (REFUND_OVER_CAPTURED), მერე ბანკს ან მაღაზიას.
        checkout (ნამდვილი მაღაზია): {"account": მაღაზიის სესია}. LLM-ს არ ეჩვენება."""
        body: dict = {"payment_id": payment_id, "amount": amount, "reason_code": reason_code}
        if checkout:
            body["checkout"] = checkout
        return _json(self.payment.post("/refunds", json=body))
