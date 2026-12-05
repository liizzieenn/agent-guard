"""ბანკის callback და სატესტო (mock) გადახდის გვერდი."""
from __future__ import annotations

import html
import sqlite3

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .deps import get_db
from .membership import sync_subscription_payment
from .orders import sync_payment
from .payments import MockProvider, PaymentError

router = APIRouter(prefix="/api/payments", tags=["payments"])


@router.post("/tbc/callback")
async def tbc_callback(request: Request, db: sqlite3.Connection = Depends(get_db)):
    """TBC აგზავნის {"PaymentId": "..."}. სხეულს არ ვენდობით: სტატუსს ბანკიდან თავად ვკითხულობთ."""
    try:
        body = await request.json()
    except ValueError:
        body = {}
    pay_id = str(body.get("PaymentId") or body.get("paymentId") or "")[:100]
    if pay_id:
        provider = request.app.state.payment_provider
        if sync_payment(db, provider, pay_id) is None:
            sync_subscription_payment(db, provider, pay_id)
    return {"ok": True}  # ბანკი 200-ს ელოდება ნებისმიერ შემთხვევაში


def _mock_provider(request: Request) -> MockProvider:
    provider = request.app.state.payment_provider
    if not isinstance(provider, MockProvider):
        raise HTTPException(404, "სატესტო გადახდა გამორთულია.")
    return provider


@router.get("/mock/{pay_id}", response_class=HTMLResponse)
def mock_checkout_page(pay_id: str, request: Request):
    provider = _mock_provider(request)
    try:
        payment = provider.describe(pay_id)
    except PaymentError:
        raise HTTPException(404, "გადახდა ვერ მოიძებნა.")
    amount = f"{payment['amount_minor'] / 100:,.2f} ₾"
    safe_id = html.escape(pay_id)
    title = html.escape(payment["title"] or f"Order {payment['order_number']}")
    save_note = ('<p class="note">ბარათი შეინახება ბანკში ყოველთვიური ავტომატური გადახდისთვის.'
                 ' გაუქმება შეგიძლია ნებისმიერ დროს „ჩემს ანგარიშზე“.</p>') if payment["save_card"] else ""
    return f"""<!DOCTYPE html><html lang="ka"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><link rel="icon" href="data:,"><title>სატესტო გადახდა</title>
<style>body{{font-family:system-ui,sans-serif;background:#eef2f6;display:grid;place-items:center;min-height:100vh;margin:0}}
.box{{background:#fff;border-radius:14px;padding:28px;width:min(380px,92vw);box-shadow:0 10px 30px rgba(0,0,0,.08)}}
h1{{font-size:1.1rem;margin:0 0 4px}}.amount{{font-size:2rem;font-weight:800;margin:14px 0}}
.note{{background:#fff7e0;color:#7a5a00;padding:10px;border-radius:8px;font-size:.85rem}}
button{{width:100%;padding:12px;border:0;border-radius:8px;font:inherit;font-weight:700;cursor:pointer;margin-top:10px}}
.pay{{background:#00a3e0;color:#fff}}.decline{{background:#f1f3f5;color:#333}}</style></head>
<body><form class="box" method="post" action="/api/payments/mock/{safe_id}">
<h1>სატესტო ბანკი (TBC-ის იმიტაცია)</h1><div>{title}</div>
<div class="amount">{amount}</div>{save_note}
<p class="note">ეს სატესტო რეჟიმია, ფული არ ჩამოიჭრება. რეალური გადახდისთვის .env-ში დააყენე STORE_PAYMENT_MODE=tbc.</p>
<button class="pay" name="action" value="approve">გადახდა</button>
<button class="decline" name="action" value="decline">უარყოფა</button></form></body></html>"""


@router.post("/mock/{pay_id}")
def mock_checkout_decide(pay_id: str, request: Request, action: str = Form(...),
                         db: sqlite3.Connection = Depends(get_db)):
    provider = _mock_provider(request)
    try:
        return_url = provider.decide(pay_id, approve=action == "approve")
    except PaymentError:
        raise HTTPException(404, "გადახდა ვერ მოიძებნა.")
    # ნამდვილ ბანკში ამას callback აკეთებს
    if sync_payment(db, provider, pay_id) is None:
        sync_subscription_payment(db, provider, pay_id)
    return RedirectResponse(return_url, status_code=303)
