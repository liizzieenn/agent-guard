import asyncio

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response

from agent.clients import Guard, Merchants, ToolError
from agent.loop import Session, ShoppingAgent
from ui.history import dump_session


class InvoiceSource(Merchants):
    async def fetch_invoice(self, merchant_id: str, account: str, order_id: int) -> str:
        assert (merchant_id, account, order_id) == ("store_main", "private-session", 42)
        return "<html>private invoice</html>"


def invoice_agent(source: Merchants) -> ShoppingAgent:
    client = httpx.Client()
    return ShoppingAgent(Guard(client, client, client), source)


def test_invoice_uses_only_the_connected_store_session(monkeypatch):
    app = FastAPI()
    seen = {}

    @app.get("/api/orders/{order_id}/invoice")
    def invoice(order_id: int, request: Request):
        seen["order_id"] = order_id
        seen["cookie"] = request.headers.get("cookie")
        return HTMLResponse("<html>private invoice</html>")

    monkeypatch.setattr("agent.clients.site_url", lambda _: "http://store.test")
    merchants = Merchants({"store_main": "http://unused.test/mcp"},
                          invoice_transport=httpx.ASGITransport(app=app))

    body = asyncio.run(merchants.fetch_invoice("store_main", "private-session", 42))

    assert body == "<html>private invoice</html>"
    assert seen == {"order_id": 42, "cookie": "store_session=private-session"}


def test_agent_invoice_is_private_and_not_saved_in_chat_history():
    agent = invoice_agent(InvoiceSource({}))
    session = Session(user_id="user-1", payment={"status": "captured", "cart_id": "cart-1", "order_id": 42},
                      carts={"cart-1": {"merchant": {"id": "store_main"}}},
                      store_accounts={"store_main": "private-session"})

    result = asyncio.run(agent._get_invoice(session))
    saved = dump_session(session)

    assert result == {"status": "ready", "order_id": 42, "note": "ინვოისი UI-ში ჩამოსატვირთად გამოჩნდება."}
    assert session.invoice_html == "<html>private invoice</html>"
    assert "private invoice" not in str(result) and "invoice_html" not in saved


def test_agent_invoice_requires_a_completed_order_and_store_account():
    agent = invoice_agent(Merchants({}))
    with pytest.raises(ToolError, match="დასრულებული შეკვეთა"):
        asyncio.run(agent._get_invoice(Session()))


@pytest.mark.parametrize(("merchant_id", "status", "content_type", "message"), [
    ("store_a", 200, "text/html", "მხარდაჭერა"),
    ("store_main", 401, "text/html", "სესია ამოიწურა"),
    ("store_main", 200, "application/json", "არასწორი ფორმატი"),
])
def test_invoice_fails_closed(monkeypatch, merchant_id, status, content_type, message):
    app = FastAPI()

    @app.get("/api/orders/{order_id}/invoice")
    def invoice(order_id: int):
        return Response(status_code=status, content=b"not an invoice",
                        headers={"content-type": content_type})

    monkeypatch.setattr("agent.clients.site_url", lambda _: "http://store.test")
    merchants = Merchants({"store_main": "http://unused.test/mcp"},
                          invoice_transport=httpx.ASGITransport(app=app))

    with pytest.raises(ToolError, match=message):
        asyncio.run(merchants.fetch_invoice(merchant_id, "private-session", 42))


def test_order_options_never_return_personal_data(monkeypatch):
    app = FastAPI()

    @app.get("/api/orders/{order_id}")
    def order(order_id: int):
        return {"order": {"id": order_id, "status": "confirmed", "can_cancel": True,
                          "can_request_refund": False, "refund_deadline": None,
                          "customer": {"phone": "hidden"}, "address": "hidden"}}

    monkeypatch.setattr("agent.clients.site_url", lambda _: "http://store.test")
    merchants = Merchants({}, invoice_transport=httpx.ASGITransport(app=app))
    result = asyncio.run(merchants.order_options("store_main", "private-session", 42))
    assert result == {"status": "confirmed", "can_cancel": True,
                      "can_request_refund": False, "refund_deadline": None}
