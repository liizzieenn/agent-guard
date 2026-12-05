"""მანდატი ვაუჩერის სახით. სტილი: styles/voucher.css.

voucher()        „აგენტის" გვერდზე, მიმდინარე საუბრის მანდატი
mandate_record() „ჩემი მანდატების" გვერდზე, ერთი შენახული მანდატი შემოწმების შედეგით
"""
import streamlit as st

from agent.loop import Session
from ui.components.icons import icon
from ui.format import INTENT_STATUS_KA, ORDER_DONE, PAYMENT_STATUS_KA, tbilisi_time
from ui.history import MandateRecord
from ui.markup import address_html, esc, kv, md, money, pill
from ui.state import last_cart

INTENT_TONE = {"active": "ok", "consumed": "ok", "pending_user": "warn", "awaiting_funds": "warn"}


def _intent_pill(intent: dict) -> str:
    status = (intent.get("state") or {}).get("status") or "pending_user"
    return pill(INTENT_STATUS_KA.get(status, status), INTENT_TONE.get(status, "block"))


def _payment_pill(payment: dict) -> str:
    ps = str(payment.get("status", ""))
    tone = "ok" if ps in ORDER_DONE else "warn" if ps == "requires_human" else "block"
    return pill(PAYMENT_STATUS_KA.get(ps) or ps, tone)


def _head(title: str, right: str) -> None:
    md(f'<div class="ag-voucher-head"><div class="ag-h">{esc(title)}</div><div class="ag-voucher-right">{right}'
       '<span class="ag-voucher-tag">AP2 · HS256</span></div></div><div class="ag-perf"></div>')


# ---------- „აგენტის" გვერდი ----------

def voucher(s: Session) -> None:
    with st.container(key="card_status"):
        if not s.intent:
            _head("მანდატი", "")
            md('<div class="ag-voucher-empty">ჯერ მიზანი არ არის. დაწერეთ, რა გინდათ, და აგენტი შეადგენს '
               'მანდატს თქვენი დასტურისთვის.</div>')
            return
        _head("მანდატი", _intent_pill(s.intent))
        rows = [("ბიუჯეტი", money(s.intent["constraints"]["max_total"]))]
        hold = s.intent.get("funding", {}).get("hold_amount")
        if hold and s.intent_status in {"active", "consumed"}:
            rows.append(("დაბლოკილი", money(hold)))
        cart = last_cart(s)
        if cart:
            rows += [("კალათა", esc(" + ".join(i["title_ka"] for i in cart["items"]))), ("მაღაზია", esc(cart["merchant"]["name_ka"])),
                     ("ჯამი", money(cart["total"], bold=True))]
        if s.payment:
            rows.append(("გადახდა", _payment_pill(s.payment)))
        kv(rows)


# ---------- „ჩემი მანდატები" ----------

def verdict(result: dict | None) -> tuple[str, str]:
    """Mandate service-ის /mandates/verify პასუხი → (ტექსტი, ტონი)."""
    if result is None:
        return "შემოწმება ვერ მოხერხდა", "info"
    codes = {r.get("code") for r in result.get("reasons", [])}
    if "MANDATE_SIGNATURE_INVALID" in codes:
        return "ხელმოწერა არასწორია", "block"
    if "MANDATE_REVOKED" in codes:
        return "გაუქმებულია", "warn"
    if "MANDATE_UNKNOWN" in codes:  # ხელმოწერა სწორია, სერვისი გადატვირთვის შემდეგ ამ მანდატს აღარ ინახავს
        return "ხელმოწერა სწორია · არქივი", "ok"
    if "MANDATE_EXPIRED" in codes:
        return "ხელმოწერა სწორია · ვადა ამოიწურა", "ok"
    return "ხელმოწერა შემოწმებულია", "ok"


def mandate_record(rec: MandateRecord, check: tuple[str, str], n: int) -> bool:
    """ერთი მანდატის ბარათი. აბრუნებს True-ს, თუ მომხმარებელმა „საუბრის გახსნას" დააჭირა."""
    intent, c = rec.intent, rec.intent["constraints"]
    hints = c.get("item_hints", {})
    what = hints.get("query_ka") or intent.get("natural_language_ka", "მანდატი")
    what += f", ზომა {hints['size']}" if hints.get("size") else ""
    text, tone = check
    with st.container(key=f"mandate_{n}"):
        md(f'<div class="ag-record-head"><div class="ag-record-title">{esc(what)}</div>{_intent_pill(intent)}</div>'
           f'<div class="ag-verify {tone}">{icon("badge-check" if tone == "ok" else "alert")}{esc(text)}</div>'
           '<div class="ag-perf"></div>')
        rows = [("ბიუჯეტი", money(c["max_total"], bold=True)),
                ("დადასტურდა", esc(tbilisi_time((intent.get("approved_by") or {}).get("at")))),
                ("მისამართი", address_html(intent.get("ship_to")))]
        hold = intent.get("funding", {}).get("hold_amount")
        if hold:
            rows.append(("დაბლოკილი", money(hold)))
        cart = rec.carts[-1] if rec.carts else None
        if cart:
            rows += [("ნივთი", esc(" + ".join(i["title_ka"] for i in cart["items"]))), ("მაღაზია", esc(cart["merchant"]["name_ka"])),
                     ("ჯამი", money(cart["total"], bold=True))]
        if rec.payment:
            order = rec.payment.get("order_id")
            rows.append(("გადახდა", _payment_pill(rec.payment) + (f" <code>{esc(order)}</code>" if order else "")))
        kv(rows)
        with st.expander("ტექნიკური დეტალები"):
            sig = intent.get("signature") or {}
            tech = [("მანდატის id", intent["id"]), ("trace", intent.get("trace_id", "—")),
                    ("ხელმოწერა", f'{sig.get("alg", "—")} · {sig.get("kid", "—")}'),
                    ("ვადა", tbilisi_time(intent.get("expires_at")))]
            if cart:
                tech.append(("კალათის მანდატი", cart["id"]))
            kv([(k, f"<code>{esc(v)}</code>") for k, v in tech])
        return st.button("საუბრის გახსნა", key=f"open_{rec.chat_id}_{n}", icon=":material/forum:")
