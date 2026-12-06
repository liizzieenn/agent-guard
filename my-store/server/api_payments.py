"""ბანკის callback და სატესტო (mock) გადახდის გვერდი."""
from __future__ import annotations

import html
import re
import sqlite3
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .deps import get_db
from .membership import sync_subscription_payment
from .orders import sync_payment
from .payments import FlittProvider, MockProvider, PaymentError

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


# სატესტო ბარათები (TBC-ის sandbox-ის მსგავსად): ნებისმიერი სწორი (Luhn) ნომერი გადის, ეს კი უარყოფილია
DECLINED_TEST_CARD = "4000000000000002"  # „ბარათზე საკმარისი თანხა არ არის"


def _luhn(number: str) -> bool:
    digits = [int(d) for d in number][::-1]
    total = sum(d if i % 2 == 0 else (d * 2 - 9 if d * 2 > 9 else d * 2) for i, d in enumerate(digits))
    return total % 10 == 0


def check_card(number: str, expiry: str, cvc: str, today: date | None = None) -> str | None:
    """ბარათის ფორმატის შემოწმება. აბრუნებს შეცდომის ტექსტს ან None-ს."""
    number = re.sub(r"[\s-]", "", number)
    if not re.fullmatch(r"\d{13,19}", number) or not _luhn(number):
        return "ბარათის ნომერი არასწორია."
    m = re.fullmatch(r"(\d{2})\s*/\s*(\d{2})", expiry.strip())
    if not m or not 1 <= int(m.group(1)) <= 12:
        return "ვადა შეიყვანე ფორმატით MM/YY."
    today = today or date.today()
    if (2000 + int(m.group(2)), int(m.group(1))) < (today.year, today.month):
        return "ბარათს ვადა გასდის."
    if not re.fullmatch(r"\d{3,4}", cvc.strip()):
        return "CVC არასწორია."
    return None


def _mask(number: str) -> str:
    digits = re.sub(r"\D", "", number)
    return digits[:6] + "*" * (len(digits) - 10) + digits[-4:]


@router.get("/mock/{pay_id}", response_class=HTMLResponse)
@router.get("/card/{pay_id}", response_class=HTMLResponse)
def mock_checkout_page(pay_id: str, request: Request, error: str = ""):
    provider = _mock_provider(request)
    try:
        payment = provider.describe(pay_id)
    except PaymentError:
        raise HTTPException(404, "გადახდა ვერ მოიძებნა.")
    amount = f"{payment['amount_minor'] / 100:,.2f} ₾"
    safe_id = html.escape(pay_id)
    title = html.escape(payment["title"] or f"Order {payment['order_number']}")
    err_html = f'<p class="err">{html.escape(error)}</p>' if error else ""
    if isinstance(provider, FlittProvider):
        page, heading = "card", "Flitt sandbox (სატესტო მერჩანტი)"
        notes = ('<p class="note">სატესტო ბარათები: 4444 5555 1111 6666 გადის, 4000 0000 0000 0002 უარყოფილია. '
                 'ნებისმიერი მომავალი ვადა და CVC.</p><p class="note">ბარათს ნამდვილი Flitt sandbox ამოწმებს და '
                 'ჭრის სატესტო თანხით. რეალური ფული არ ჩამოიჭრება.</p>')
    else:
        page, heading = "mock", "სატესტო ბანკი (TBC-ის იმიტაცია)"
        notes = ('<p class="note">სატესტო ბარათები: 4111 1111 1111 1111 გადის, 4000 0000 0000 0002 უარყოფილია. '
                 'ნებისმიერი მომავალი ვადა და CVC.</p><p class="note">ეს სატესტო რეჟიმია, ფული არ ჩამოიჭრება. '
                 'ნამდვილი sandbox-ისთვის .env-ში დააყენე STORE_PAYMENT_MODE=flitt.</p>')
    save_note = ('<p class="note">ბარათი შეინახება ბანკში ყოველთვიური ავტომატური გადახდისთვის.'
                 ' გაუქმება შეგიძლია ნებისმიერ დროს „ჩემს ანგარიშზე“.</p>') if payment["save_card"] else ""
    return f"""<!DOCTYPE html><html lang="ka"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><link rel="icon" href="data:,"><title>სატესტო გადახდა</title>
<style>body{{font-family:system-ui,sans-serif;background:#eef2f6;display:grid;place-items:center;min-height:100vh;margin:0}}
.box{{background:#fff;border-radius:14px;padding:28px;width:min(380px,92vw);box-shadow:0 10px 30px rgba(0,0,0,.08)}}
h1{{font-size:1.1rem;margin:0 0 4px}}.amount{{font-size:2rem;font-weight:800;margin:14px 0}}
.note{{background:#fff7e0;color:#7a5a00;padding:10px;border-radius:8px;font-size:.85rem}}
button{{width:100%;padding:12px;border:0;border-radius:8px;font:inherit;font-weight:700;cursor:pointer;margin-top:10px}}
.pay{{background:#00a3e0;color:#fff}}.decline{{background:#f1f3f5;color:#333}}
label{{display:block;font-size:.85rem;margin-top:10px;color:#444}}
input{{width:100%;box-sizing:border-box;padding:10px;border:1px solid #cfd6de;border-radius:8px;font:inherit}}
.row{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}.err{{background:#fde8e8;color:#9b1c1c;padding:10px;border-radius:8px}}</style></head>
<body><form class="box" method="post" action="/api/payments/{page}/{safe_id}">
<h1>{heading}</h1><div>{title}</div>
<div class="amount">{amount}</div>{save_note}{err_html}
<label>ბარათის ნომერი<input name="card_number" inputmode="numeric" autocomplete="cc-number" placeholder="4111 1111 1111 1111"></label>
<div class="row"><label>ვადა<input name="card_expiry" autocomplete="cc-exp" placeholder="MM/YY"></label>
<label>CVC<input name="card_cvc" inputmode="numeric" autocomplete="cc-csc" placeholder="123"></label></div>
<label>ბარათის მფლობელი<input name="card_holder" autocomplete="cc-name"></label>
{notes}
<button class="pay" name="action" value="approve">გადახდა</button>
<button class="decline" name="action" value="decline">უარყოფა</button></form></body></html>"""


@router.post("/mock/{pay_id}")
@router.post("/card/{pay_id}")
def mock_checkout_decide(pay_id: str, request: Request, action: str = Form(...), card_number: str = Form(""),
                         card_expiry: str = Form(""), card_cvc: str = Form(""), card_holder: str = Form(""),
                         db: sqlite3.Connection = Depends(get_db)):
    provider = _mock_provider(request)
    approve, mask = action == "approve", "411111******1111"
    if approve:  # ბარათის მონაცემები მხოლოდ მოწმდება; ინახება მხოლოდ ნიღაბი (6 + 4 ციფრი)
        error = check_card(card_number, card_expiry, card_cvc)
        if error:
            page = mock_checkout_page(pay_id, request, error)
            return HTMLResponse(page, status_code=400)
        number = re.sub(r"\D", "", card_number)
        approve, mask = number != DECLINED_TEST_CARD, _mask(number)
    try:
        if isinstance(provider, FlittProvider) and action == "approve":  # ბარათს ნამდვილი Flitt sandbox ჭრის
            return_url = provider.charge_card(pay_id, number, card_expiry, card_cvc,
                                              request.client.host if request.client else "")
        else:
            return_url = provider.decide(pay_id, approve=approve, card_mask=mask)
    except PaymentError as exc:
        if isinstance(provider, FlittProvider) and "Flitt" in str(exc):
            return HTMLResponse(mock_checkout_page(pay_id, request, "ბანკთან კავშირი ვერ მოხერხდა. სცადეთ ხელახლა."),
                                status_code=502)
        raise HTTPException(404, "გადახდა ვერ მოიძებნა.")
    # ნამდვილ ბანკში ამას callback აკეთებს
    if sync_payment(db, provider, pay_id) is None:
        sync_subscription_payment(db, provider, pay_id)
    return RedirectResponse(return_url, status_code=303)
