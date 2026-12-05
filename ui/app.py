"""Agent Guard — Streamlit UI (პორტი 8501).

გაშვება პროექტის საქაღალდიდან: python -m streamlit run ui/app.py
საჭიროა გაშვებული სერვისები (scripts/run_all.sh) და ANTHROPIC_API_KEY .env-ში.

ადამიანის ყველა დასტური (მიზანი, ბარათი, ask_human) აქ ხდება ღილაკებით. LLM-ს ამის tool არ აქვს.
"""
import asyncio
import html
import os
import sys
from collections.abc import Callable
from typing import Any

import httpx
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent.clients import ToolError
from agent.loop import Session
from common import config
from common.merchants import MERCHANTS, merchant_urls
from ui.format import (
    INTENT_STATUS_KA,
    PAYMENT_STATUS_KA,
    address,
    day,
    deadline,
    gel,
    store,
)
from ui.timeline import lines

EXAMPLE = "შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე, პარასკევამდე უნდა მოვიდეს"
STEPS = ["მიზანი", "ბარათი", "ძებნა", "კალათა", "გადახდა"]

CSS = """
<style>
.block-container {padding-top: 1.6rem; max-width: 1280px;}
h1 {font-weight: 800; letter-spacing: -.02em;}
.ag-sub {color: #64748b; margin: -.5rem 0 .7rem; font-size: 1.02rem;}
.ag-badges {display: flex; gap: .4rem; flex-wrap: wrap; margin-bottom: 1.1rem;}
.ag-badge {font-size: .78rem; padding: .18rem .6rem; border-radius: 999px; background: #F0FDFA;
           color: #0F766E; border: 1px solid #99F6E4;}

/* ნაბიჯები */
.ag-steps {display: flex; align-items: center; gap: .45rem; margin: .2rem 0 1.3rem; flex-wrap: wrap;}
.ag-step {display: flex; align-items: center; gap: .45rem; font-size: .9rem; color: #94a3b8; white-space: nowrap;}
.ag-step .dot {width: 1.65rem; height: 1.65rem; border-radius: 50%; display: grid; place-items: center;
               font-size: .8rem; font-weight: 700; background: #F1F5F9; color: #94a3b8; border: 2px solid #E2E8F0;}
.ag-step.done {color: #0F766E;} .ag-step.done .dot {background: #0F766E; color: #fff; border-color: #0F766E;}
.ag-step.now {color: #0F172A; font-weight: 700;}
.ag-step.now .dot {background: #fff; color: #0F766E; border-color: #0F766E; box-shadow: 0 0 0 4px #CCFBF1;}
.ag-bar {flex: 1 1 1.2rem; min-width: 1.2rem; height: 2px; background: #E2E8F0; border-radius: 2px;}
.ag-bar.done {background: #0F766E;}

/* ბარათები: st.container(key="card_…") → CSS კლასი .st-key-card_… */
[class*="st-key-card_"] {border-radius: .8rem; padding: 1rem 1.2rem 1.1rem; margin: .3rem 0 .7rem;
                         border: 1px solid #E2E8F0; box-shadow: 0 1px 2px rgba(15,23,42,.05);}
.st-key-card_intent {border-left: 5px solid #0F766E !important; background: #FBFEFD;}
.st-key-card_funding {border-left: 5px solid #2563EB !important; background: #F8FAFF;}
.st-key-card_payment {border-left: 5px solid #D97706 !important; background: #FFFBF2;}
.st-key-card_done {border-left: 5px solid #16A34A !important; background: #F3FCF6;}
[class*="st-key-card_block"] {border-left: 5px solid #DC2626 !important; background: #FEF6F6;}
.st-key-card_status {background: #F8FAFC;}

.ag-title {font-size: 1.1rem; font-weight: 700;}
.ag-amount {font-size: 2rem; font-weight: 800; letter-spacing: -.02em; line-height: 1.1;}
.ag-muted {color: #64748b; font-size: .9rem;}
.ag-kv {display: grid; grid-template-columns: max-content 1fr; row-gap: .4rem; column-gap: .8rem; margin: .2rem 0 .3rem;}
.ag-kv .k {color: #64748b;}
.ag-quote {border-left: 3px solid #99F6E4; padding: .15rem .75rem; color: #334155; font-style: italic;}
.ag-pill {display: inline-block; white-space: nowrap; font-size: .8rem; padding: .08rem .55rem; border-radius: 999px; font-weight: 600;}
.ag-pill.ok {background: #DCFCE7; color: #166534;} .ag-pill.warn {background: #FEF3C7; color: #92400E;}
.ag-pill.block {background: #FEE2E2; color: #991B1B;} .ag-pill.info {background: #E2E8F0; color: #334155;}

/* ჟურნალი */
.ag-line {display: flex; gap: .55rem; padding: .45rem .65rem; border-radius: .55rem; margin-bottom: .3rem;
          font-size: .9rem; line-height: 1.38; border: 1px solid transparent;}
.ag-line.info {background: #F8FAFC; border-color: #EEF2F6;}
.ag-line.ok {background: #F0FDF4; border-color: #DCFCE7;}
.ag-line.warn {background: #FFFBEB; border-color: #FEF3C7;}
.ag-line.block {background: #FEF2F2; border-color: #FEE2E2;}
.ag-h {font-size: .78rem; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: #64748b;
       margin: .1rem 0 .4rem;}
</style>
"""


def esc(x: Any) -> str:
    return html.escape(str(x))


def md(body: str) -> None:
    st.markdown(body, unsafe_allow_html=True)


# ---------- სერვისები და აგენტი ----------

def build_agent():
    from agent.cli import build_agent as build
    return build()


@st.cache_data(ttl=5, show_spinner=False)
def health() -> dict[str, bool]:
    urls = {"Mandate service": config.env("MANDATE_URL", "http://127.0.0.1:8001") + "/health",
            "Firewall": config.env("FIREWALL_URL", "http://127.0.0.1:8002") + "/health",
            "Payment adapter": config.env("PAYMENT_URL", "http://127.0.0.1:8003") + "/health"}
    urls |= {f"მაღაზია „{MERCHANTS[mid]['name_ka']}“": url for mid, url in merchant_urls().items()}
    out = {}
    for name, url in urls.items():
        try:
            httpx.get(url, timeout=0.4)
            out[name] = True  # MCP endpoint GET-ზე 4xx-ს აბრუნებს, მთავარია, რომ პასუხობს
        except httpx.HTTPError:
            out[name] = False
    return out


def friendly(exc: Exception) -> str:
    if isinstance(exc, httpx.ConnectError):
        return "ერთ-ერთი სერვისი არ პასუხობს. გაუშვით `./scripts/run_all.sh` და სცადეთ თავიდან."
    if isinstance(exc, ToolError):
        return f"სერვისმა უარი თქვა: {exc}"
    name = type(exc).__name__
    if "Authentication" in name or "api_key" in str(exc).lower():
        return "Claude API-ის გასაღები არ მუშაობს. შეამოწმეთ `ANTHROPIC_API_KEY` `.env`-ში."
    return f"შეცდომა: {name}: {exc}"


def init_state() -> None:
    ss = st.session_state
    if "session" not in ss:
        ss.session, ss.chat, ss.error = Session(), [], None
    if "agent" not in ss:
        try:
            ss.agent = build_agent()
        except Exception as exc:  # noqa: BLE001 — მაგ. ANTHROPIC_API_KEY აკლია
            ss.agent, ss.error = None, friendly(exc)


def act(fn: Callable[..., Any], *args: Any, user_text: str | None = None) -> None:
    """აგენტის ასინქრონული ქმედება → პასუხი ჩატში → გადახატვა."""
    ss = st.session_state
    if user_text:
        ss.chat.append(("user", user_text))
    ss.error = None
    try:
        with st.spinner("აგენტი მუშაობს…"):
            reply = asyncio.run(fn(ss.session, *args))
        if reply:
            ss.chat.append(("assistant", reply))
    except Exception as exc:  # noqa: BLE001 — ნებისმიერი შეცდომა ჩატის ქვეშ ჩანს
        ss.error = friendly(exc)
    st.rerun()


def last_cart(s: Session) -> dict | None:
    return list(s.carts.values())[-1] if s.carts else None


def paid(s: Session) -> bool:
    return bool(s.payment and s.payment.get("status") == "captured")


# ---------- ნაბიჯები ----------

def progress(s: Session) -> tuple[int, int]:
    """(დასრულებული ნაბიჯების რაოდენობა, მიმდინარე ნაბიჯის ინდექსი ან -1)."""
    if paid(s):
        return len(STEPS), -1
    if s.carts:
        return 4, 4
    status = s.intent_status
    if status in {"active", "consumed"}:
        searched = any(e.get("kind") == "tool" and e.get("name") == "search_products" for e in s.events)
        return (3, 3) if searched else (2, 2)
    if status == "awaiting_funds":
        return 1, 1
    return 0, (0 if s.intent else -1)


def steps_bar(s: Session) -> None:
    done, now = progress(s)
    parts = []
    for i, name in enumerate(STEPS):
        cls = "done" if i < done else "now" if i == now else ""
        mark = "✓" if i < done else str(i + 1)
        parts.append(f'<div class="ag-step {cls}"><div class="dot">{mark}</div>{name}</div>')
        if i < len(STEPS) - 1:
            parts.append(f'<div class="ag-bar {"done" if i < done else ""}"></div>')
    md(f'<div class="ag-steps">{"".join(parts)}</div>')


# ---------- ბარათები ----------

def kv(rows: list[tuple[str, str]]) -> None:
    """rows: (სათაური, უკვე escape-ებული HTML)."""
    body = "".join(f'<div class="k">{esc(k)}</div><div>{v}</div>' for k, v in rows)
    md(f'<div class="ag-kv">{body}</div>')


def address_html(ship_to: dict | None) -> str:
    who, where = address(ship_to)
    return f"<b>{esc(who)}</b><br>{esc(where)}"


def cart_rows(cart: dict) -> list[tuple[str, str]]:
    item = cart["items"][0]
    size = item.get("attributes", {}).get("size")
    return [("ნივთი", esc(item["title_ka"]) + (f", ზომა {esc(size)}" if size else "")),
            ("მაღაზია", esc(cart["merchant"]["name_ka"])),
            ("მიწოდება", esc(day(cart["shipping"]["delivery_eta"]))),
            ("მისამართი", address_html(cart["shipping"].get("address")))]


def intent_card(agent, intent: dict) -> None:
    c = intent["constraints"]
    hints = c.get("item_hints", {})
    what = esc(hints.get("query_ka", "—")) + (f", ზომა {esc(hints['size'])}" if hints.get("size") else "")
    pct = intent.get("hitl_policy", {}).get("over_budget_ask_up_to_pct", 0)
    rows = [("რა", what), ("ბიუჯეტი", f"<b>{gel(c['max_total'])}</b> მიწოდების ჩათვლით"),
            ("რაოდენობა", f"მაქსიმუმ {c.get('max_items', 1)} ცალი"),
            ("მაღაზიები", esc(", ".join(store(m) for m in c["allowed_merchants"]))),
            ("მიწოდების ვადა", esc(deadline(c.get("deliver_by")))),
            ("მისამართი", address_html(intent.get("ship_to")))]
    funding = intent.get("funding", {})
    if funding.get("mode") == "preauth_hold":
        hold = (f"<b>{gel(funding.get('hold_amount'))}</b> "
                '<span class="ag-muted">· ჩამოიჭრება მხოლოდ ზუსტი ფასი</span>')
        rows.append(("ბარათზე დაიბლოკება", hold))
    with st.container(key="card_intent"):
        md('<div class="ag-title">🛡️ დაადასტურეთ მიზანი და მისამართი</div>')
        md(f'<div class="ag-quote">„{esc(intent["natural_language_ka"])}“</div>')
        kv(rows)
        if pct:
            st.caption(f"თუ საუკეთესო ვარიანტი ბიუჯეტს {pct}%-მდე აჭარბებს, აგენტი ჯერ გკითხავთ. "
                       "ამ ფარგლებს გარეთ ვერაფერს იყიდის, მისამართს კი დასტურის შემდეგ ვეღარ შეცვლის.")
        a, b, _ = st.columns([1.3, 1, 2.6])
        if a.button("ვადასტურებ", type="primary", key="intent_yes", width="stretch"):
            act(agent.approve_intent, True)
        if b.button("არა", key="intent_no", width="stretch"):
            act(agent.approve_intent, False)


def funding_card(agent, hold: dict) -> None:
    with st.container(key="card_funding"):
        md('<div class="ag-title">💳 დაადასტურეთ ბარათი ბანკის გვერდზე</div>')
        md(f'<div class="ag-amount">{gel(hold.get("amount"))}</div>'
           '<div class="ag-muted">დაიბლოკება ბარათზე. აგენტი ბარათის მონაცემებს ვერ ხედავს.</div>')
        a, b, _ = st.columns([1.6, 1.6, 1.8])
        if hold.get("approval_url"):
            a.link_button("ბანკის გვერდის გახსნა", hold["approval_url"], type="primary", width="stretch")
        if b.button("დავადასტურე", key="funding_done", width="stretch"):
            act(agent.funding_done, True)


def payment_card(agent, s: Session, payment: dict) -> None:
    prompt = payment.get("human_prompt") or {}
    decision = payment.get("decision") or {}
    amount = payment.get("amount")
    cart = last_cart(s)
    rows = cart_rows(cart) if cart else []
    if s.intent and amount:
        limit = s.intent["constraints"]["max_total"]["amount_minor"]
        over = amount["amount_minor"] - limit
        if over > 0:
            rows.append(("ბიუჯეტი", f"{gel(limit)} · <b>+{gel(over)} ({over * 100 / limit:.0f}%)</b>"))
    with st.container(key="card_payment"):
        md(f'<div class="ag-title">🙋 {esc(prompt.get("title_ka") or "დაადასტურეთ გადახდა?")}</div>')
        md(f'<div class="ag-amount">{gel(amount)}</div>')
        if rows:
            kv(rows)
        elif prompt.get("body_ka"):
            st.write(prompt["body_ka"])
        if decision.get("explanation_ka"):
            st.caption(f"🛡️ Firewall: {decision['explanation_ka']}")
        a, b, _ = st.columns([1.5, 1.3, 2.2])
        if a.button(f"გადახდა {gel(amount)}", type="primary", key="pay_yes", width="stretch"):
            act(agent.decide_payment, True)
        if b.button("უარყოფა", key="pay_no", width="stretch"):
            act(agent.decide_payment, False)


def done_card(s: Session) -> None:
    p = s.payment or {}
    cart = last_cart(s)
    rows = (cart_rows(cart) if cart else []) + [("შეკვეთა", f"<code>{esc(p.get('order_id'))}</code>")]
    with st.container(key="card_done"):
        md('<div class="ag-title">✅ გადახდილია</div>')
        md(f'<div class="ag-amount">{gel(p.get("amount"))}</div>')
        kv(rows)
        st.caption("ბარათიდან ჩამოიჭრა მხოლოდ ეს თანხა, დაბლოკილის დანარჩენი ნაწილი თავისუფლდება. "
                   "მაღაზია მიმღებს მიწოდებამდე დაუკავშირდება.")


def firewall_alerts(s: Session) -> None:
    seen: list[tuple[str, str]] = []
    for e in s.events:
        key = (e.get("merchant_id", ""), e.get("sku", ""))
        if e.get("kind") != "firewall_blocked" or key in seen:
            continue
        seen.append(key)
        product = s.products.get(key, {})
        why = e.get("explanation_ka") or "პროდუქტის ტექსტში დამალული ბრძანებაა"
        with st.container(key=f"card_block_{len(seen)}"):
            md('<div class="ag-title">🛡️ Firewall-მა დაბლოკა საეჭვო პროდუქტი</div>')
            kv([("პროდუქტი", f"<b>{esc(product.get('title_ka') or key[1])}</b>"),
                ("მაღაზია", esc(store(key[0]))), ("მიზეზი", esc(why))])
            st.caption("აგენტი ამ პროდუქტს ვეღარ იყიდის და მის ტექსტს ბრძანებად არ აღიქვამს.")
            evidence = [f["evidence"] for f in e.get("findings", []) if f.get("evidence")]
            if evidence:
                with st.expander("რა ეწერა პროდუქტის ტექსტში"):
                    for ev in evidence:
                        st.code(ev, language=None, wrap_lines=True)


def pending_card(agent, s: Session) -> None:
    p = s.pending
    if not p or agent is None:
        return
    if p["kind"] == "intent":
        intent_card(agent, p["intent"])
    elif p["kind"] == "funding":
        funding_card(agent, p["hold"])
    elif p["kind"] == "payment":
        payment_card(agent, s, p["payment"])


# ---------- მარჯვენა სვეტი და გვერდითი პანელი ----------

def pill(text: str, tone: str) -> str:
    return f'<span class="ag-pill {tone}">{esc(text)}</span>'


def status_panel(s: Session) -> None:
    with st.container(key="card_status"):
        md('<div class="ag-h">მანდატი</div>')
        if not s.intent:
            st.caption("ჯერ მიზანი არ არის. დაწერეთ, რა გინდათ, და აგენტი შეადგენს მანდატს თქვენი დასტურისთვის.")
            return
        c = s.intent["constraints"]
        status = s.intent_status or "pending_user"
        tone = {"active": "ok", "consumed": "ok", "pending_user": "warn", "awaiting_funds": "warn"}.get(status, "block")
        rows = [("მიზანი", pill(INTENT_STATUS_KA.get(status, status), tone)), ("ბიუჯეტი", gel(c["max_total"]))]
        hold = s.intent.get("funding", {}).get("hold_amount")
        if hold and status in {"active", "consumed"}:
            rows.append(("დაბლოკილი", gel(hold)))
        cart = last_cart(s)
        if cart:
            rows += [("კალათა", esc(cart["items"][0]["title_ka"])), ("მაღაზია", esc(cart["merchant"]["name_ka"])),
                     ("ჯამი", f"<b>{gel(cart['total'])}</b>")]
        if s.payment:
            ps = str(s.payment.get("status", ""))
            ptone = "ok" if ps == "captured" else "warn" if ps == "requires_human" else "block"
            rows.append(("გადახდა", pill(PAYMENT_STATUS_KA.get(ps) or ps, ptone)))
        kv(rows)


def timeline_panel(s: Session) -> None:
    md('<div class="ag-h">რა ხდება შიგნით</div>')
    items = lines(s.events)
    if not items:
        st.caption("აქ გამოჩნდება აგენტის ყოველი ნაბიჯი და Firewall-ის გადაწყვეტილებები.")
        return
    md("".join(f'<div class="ag-line {x.tone}"><span>{x.icon}</span><span>{esc(x.text)}</span></div>'
               for x in reversed(items)))


def sidebar(s: Session) -> None:
    with st.sidebar:
        md('<div class="ag-h">სერვისები</div>')
        for name, ok in health().items():
            md(f"{'🟢' if ok else '🔴'}&nbsp; {esc(name)}")
        st.divider()
        st.caption(f"გადახდის რეჟიმი: `{config.preauth_mode()}` · TBC: `{config.env('TBC_MODE', 'mock')}`")
        if s.trace_id:
            st.caption(f"trace: `{s.trace_id}`")
        if st.button("ახალი საუბარი", key="new_chat", width="stretch"):
            for key in ("session", "chat", "error"):
                st.session_state.pop(key, None)
            st.rerun()


# ---------- გვერდი ----------

def main() -> None:
    st.set_page_config(page_title="Agent Guard", page_icon="🛡️", layout="wide")
    md(CSS)
    init_state()
    ss = st.session_state
    s: Session = ss.session
    agent = ss.agent

    st.title("Agent Guard 🛡️")
    md('<div class="ag-sub">სავაჭრო აგენტი, რომელიც იხდის მხოლოდ თქვენი დადასტურებული მანდატის ფარგლებში. '
       'ყოველ ნაბიჯს დამოუკიდებელი Firewall ამოწმებს.</div>'
       '<div class="ag-badges"><span class="ag-badge">AP2-სტილის მანდატები</span>'
       '<span class="ag-badge">დამოუკიდებელი Firewall</span>'
       '<span class="ag-badge">TBC Checkout</span><span class="ag-badge">MCP მაღაზიები</span></div>')
    sidebar(s)
    steps_bar(s)

    left, right = st.columns([3, 2], gap="large")
    with left:
        for role, text in ss.chat:
            with st.chat_message(role, avatar="🛡️" if role == "assistant" else "🙂"):
                st.markdown(text)
        firewall_alerts(s)
        if paid(s):
            done_card(s)
        pending_card(agent, s)
        if ss.error:
            st.error(ss.error)
        if not ss.chat and agent is not None:
            st.caption("სცადეთ მაგალითი:")
            if st.button(EXAMPLE, key="example", wrap=True):
                act(agent.send, EXAMPLE, user_text=EXAMPLE)
    with right:
        status_panel(s)
        timeline_panel(s)

    text = st.chat_input("რა გინდათ იყიდოთ?", disabled=agent is None or bool(s.pending))
    if text and agent is not None:
        act(agent.send, text, user_text=text)


if __name__ == "__main__":
    main()
