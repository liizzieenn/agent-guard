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
DEMO_ADDRESS = "მიმღები: ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას გამზ. 12, ბინა 5"
# დემო სცენარები: (key, ღილაკი, აღწერა, მესიჯი, ბანკმა უარყოს?)
SCENARIOS = [
    ("demo_full", "1. სრული ყიდვა", "აგენტი ქურთუკს ყიდულობს, Firewall გზაში საეჭვო პროდუქტს ბლოკავს",
     f"შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე, პარასკევამდე. {DEMO_ADDRESS}", False),
    ("demo_budget", "2. ბიუჯეტს აჭარბებს", "ბიუჯეტი 230₾-ია: 239₾-იან ქურთუკზე აგენტი ჯერ თქვენ გეკითხებათ",
     f"შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 230₾-მდე, პარასკევამდე. {DEMO_ADDRESS}", False),
    ("demo_decline", "3. ბანკი უარყოფს", "ბანკი გადახდას უარყოფს (არასაკმარისი თანხა). ფული არ ჩამოიჭრება",
     f"შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე, პარასკევამდე. {DEMO_ADDRESS}", True),
]
REFUND_TEXT = "ქურთუკი ზომაში არ მოერგო, თანხა დამიბრუნეთ"
PRICE_SHOCK = {"merchant_id": "store_b", "sku": "B02", "amount_minor": 28900}  # „ლაგოდეხი" 239₾ → 289₾
STEPS = ["მიზანი", "ბარათი", "ძებნა", "კალათა", "გადახდა"]

CSS = """
<style>
/* landing-ის სტილი: თეთრი, ბევრი სივრცე, შავი pill ღილაკები, მწვანე აქცენტი */
:root {--ink: #0B1220; --ink2: #334155; --mute: #64748B; --line: #E7EAF0; --tint: #F7F8FA;
       --green: #059669; --green-soft: #ECFDF5; --red: #DC2626; --red-soft: #FEF2F2;
       --amber: #B45309; --amber-soft: #FFFBEB; --blue: #2563EB; --blue-soft: #EFF6FF;}
header[data-testid="stHeader"] {background: transparent; height: 0;}
[data-testid="stDecoration"], footer {display: none;}
.block-container {padding-top: 1.1rem; padding-bottom: 6rem; max-width: 1180px;}
h1, h2, h3 {letter-spacing: -.02em;}

/* ზედა ზოლი */
.ag-top {display: flex; align-items: center; gap: .8rem; padding: .2rem 0 1rem; margin-bottom: 1.2rem;
         border-bottom: 1px solid var(--line);}
.ag-logo {display: flex; align-items: center; gap: .55rem; font-weight: 800; font-size: 1.12rem; color: var(--ink);}
.ag-logo .m {display: grid; place-items: center; width: 2rem; height: 2rem; border-radius: .6rem; background: var(--ink);
             font-size: .95rem;}
.ag-top .sp {flex: 1;}
.ag-top a.home {color: var(--ink2); text-decoration: none; font-size: .9rem; padding: .35rem .85rem;
                border: 1px solid var(--line); border-radius: 999px;}
.ag-top a.home:hover {background: var(--tint);}
.ag-tag {font-size: .78rem; font-weight: 600; padding: .22rem .7rem; border-radius: 999px; background: var(--green-soft);
         color: var(--green); border: 1px solid #D1FAE5;}

/* მისალმება (ცარიელი საუბარი) */
.ag-hello {text-align: center; padding: 1.6rem 0 1.2rem;}
.ag-hello h2 {font-size: 2.1rem; font-weight: 800; margin: 0; padding: 0;}
.ag-hello p {color: var(--mute); margin: .5rem auto 0; max-width: 34rem;}
[class*="st-key-sc_"] {border: 1px solid var(--line); border-radius: 1rem; padding: 1.05rem 1.1rem .9rem;
                       background: #fff; transition: box-shadow .2s, transform .2s; height: 100%;}
[class*="st-key-sc_"]:hover {box-shadow: 0 12px 30px rgba(11,18,32,.08); transform: translateY(-2px);}
.ag-sc-n {display: grid; place-items: center; width: 1.9rem; height: 1.9rem; border-radius: 50%; background: var(--tint);
          font-weight: 700; font-size: .85rem; margin-bottom: .55rem;}
.ag-sc-t {font-weight: 700; font-size: 1.02rem;}
.ag-sc-d {color: var(--mute); font-size: .88rem; line-height: 1.45; min-height: 2.6rem; margin-top: .15rem;}
.st-key-example button {background: var(--tint); border: 1px dashed #CBD5E1; color: var(--ink2);}

/* ნაბიჯები */
.ag-steps {display: flex; align-items: center; gap: .5rem; margin: 0 0 1.4rem; flex-wrap: wrap;}
.ag-step {display: flex; align-items: center; gap: .45rem; font-size: .88rem; color: #94A3B8; white-space: nowrap;}
.ag-step .dot {width: 1.6rem; height: 1.6rem; border-radius: 50%; display: grid; place-items: center;
               font-size: .78rem; font-weight: 700; background: #fff; color: #94A3B8; border: 1.5px solid var(--line);}
.ag-step.done {color: var(--ink2);} .ag-step.done .dot {background: var(--green); color: #fff; border-color: var(--green);}
.ag-step.now {color: var(--ink); font-weight: 700;}
.ag-step.now .dot {background: var(--ink); color: #fff; border-color: var(--ink); box-shadow: 0 0 0 4px #E2E8F0;}
.ag-bar {flex: 1 1 1.2rem; min-width: 1.2rem; height: 1.5px; background: var(--line);}
.ag-bar.done {background: var(--green);}

/* ჩატი */
[data-testid="stChatMessage"] {background: transparent; padding: .35rem 0;}
[data-testid="stChatInput"] {border-radius: 999px;}
[data-testid="stChatInput"] > div {border-radius: 999px;}

/* ბარათები: st.container(key="card_…") → CSS კლასი .st-key-card_… */
[class*="st-key-card_"] {border-radius: 1.1rem; padding: 1.15rem 1.3rem 1.2rem; margin: .4rem 0 .8rem; background: #fff;
                         border: 1px solid var(--line); box-shadow: 0 10px 28px rgba(11,18,32,.06), 0 1px 3px rgba(11,18,32,.04);}
.st-key-card_intent {border-top: 3px solid var(--green) !important;}
.st-key-card_funding {border-top: 3px solid var(--blue) !important;}
.st-key-card_payment {border-top: 3px solid #F59E0B !important;}
.st-key-card_done {border-top: 3px solid var(--green) !important;}
[class*="st-key-card_block"] {border-top: 3px solid var(--red) !important; background: #FFFCFC;}
.st-key-card_status {box-shadow: none; background: var(--tint);}

.ag-title {font-size: 1.08rem; font-weight: 700;}
.ag-amount {font-size: 2.1rem; font-weight: 800; letter-spacing: -.03em; line-height: 1.1; margin: .1rem 0 .2rem;}
.ag-muted {color: var(--mute); font-size: .9rem;}
.ag-kv {display: grid; grid-template-columns: max-content 1fr; row-gap: 0; column-gap: 1rem; margin: .5rem 0 .4rem;}
.ag-kv > div {padding: .42rem 0; border-bottom: 1px dashed var(--line);}
.ag-kv > div:nth-last-child(-n+2) {border-bottom: 0;}
.ag-kv .k {color: var(--mute);}
.ag-quote {background: var(--tint); border-radius: .8rem; padding: .55rem .85rem; color: var(--ink2); margin: .5rem 0 .2rem;}
.ag-pill {display: inline-block; white-space: nowrap; font-size: .78rem; padding: .1rem .6rem; border-radius: 999px; font-weight: 600;}
.ag-pill.ok {background: #DCFCE7; color: #166534;} .ag-pill.warn {background: #FEF3C7; color: #92400E;}
.ag-pill.block {background: #FEE2E2; color: #991B1B;} .ag-pill.info {background: #E2E8F0; color: #334155;}

/* ჟურნალი */
.ag-line {display: flex; gap: .6rem; padding: .5rem .2rem; font-size: .88rem; line-height: 1.4;
          border-bottom: 1px solid var(--line);}
.ag-line > span:first-child {flex: none; width: 1.4rem; text-align: center;}
.ag-line.ok > span:last-child {color: #166534;}
.ag-line.warn {background: var(--amber-soft); border-radius: .5rem; border-bottom-color: transparent; margin: .15rem 0;}
.ag-line.block {background: var(--red-soft); border-radius: .5rem; border-bottom-color: transparent; margin: .15rem 0;}
.ag-h {font-size: .74rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--mute);
       margin: .3rem 0 .5rem;}
.ag-svc {display: flex; align-items: center; gap: .5rem; font-size: .88rem; padding: .15rem 0; color: var(--ink2);}
.ag-svc i {width: .5rem; height: .5rem; border-radius: 50%; background: var(--green);}
.ag-svc i.off {background: var(--red);}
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
    return bool(s.payment and s.payment.get("status") in {"captured", "partially_refunded", "refunded"})


# ---------- დემოს პანელი (სცენაზე სცენარების ჩართვა) ----------

def store_base(agent, merchant_id: str) -> str | None:
    target = agent.merchants.targets.get(merchant_id)
    return target.rsplit("/mcp", 1)[0] if isinstance(target, str) else None


def demo_decline(agent) -> None:
    """Payment adapter-ის mock ბანკი შემდეგ ოპერაციას უარყოფს (მხოლოდ TBC_MODE=mock)."""
    r = agent.guard.payment.post("/admin/demo/decline", json={"result_code": "decline_not_sufficient_funds"})
    if r.status_code >= 400:
        raise ToolError("ბანკის უარის სიმულაცია მხოლოდ TBC_MODE=mock რეჟიმში მუშაობს.")


def price_shock(agent, on: bool) -> None:
    base = store_base(agent, PRICE_SHOCK["merchant_id"])
    if base is None:
        raise ToolError("ფასის შოკი მხოლოდ გაშვებულ მაღაზიაზე მუშაობს.")
    if on:
        httpx.post(f"{base}/admin/price-shock", json={k: PRICE_SHOCK[k] for k in ("sku", "amount_minor")}, timeout=3)
    else:
        httpx.delete(f"{base}/admin/price-shock", timeout=3)


def start_scenario(agent, text: str, decline: bool) -> None:
    ss = st.session_state
    if decline:
        try:
            demo_decline(agent)
        except Exception as exc:  # noqa: BLE001
            ss.error = friendly(exc)
            st.rerun()
    act(agent.send, text, user_text=text)


def welcome(agent) -> None:
    """ცარიელი საუბარი: მისალმება, სამი დემო სცენარი და მაგალითი."""
    md('<div class="ag-hello"><h2>რა გინდათ იყიდოთ?</h2>'
       '<p>დაწერეთ ჩვეულებრივ ქართულად ან აირჩიეთ სცენარი. აგენტი არაფერს გადაიხდის თქვენი დასტურის გარეშე.</p></div>')
    cols = st.columns(len(SCENARIOS), gap="medium")
    for i, (col, (key, label, note, text, decline)) in enumerate(zip(cols, SCENARIOS), 1):
        title = label.split(". ", 1)[-1]
        with col, st.container(key=f"sc_{key}"):
            md(f'<div class="ag-sc-n">{i}</div><div class="ag-sc-t">{esc(title)}</div>'
               f'<div class="ag-sc-d">{esc(note)}</div>')
            if st.button("დაწყება →", key=key, width="stretch", type="primary" if i == 1 else "secondary"):
                start_scenario(agent, text, decline)
    md('<div class="ag-muted" style="text-align:center;margin:1.3rem 0 .4rem">ან სცადეთ მაგალითი</div>')
    _, mid, _ = st.columns([1, 3, 1])
    with mid:
        if st.button(EXAMPLE, key="example", width="stretch"):
            act(agent.send, EXAMPLE, user_text=EXAMPLE)


def demo_panel(agent) -> None:
    ss = st.session_state
    md('<div class="ag-h">დემოს მართვა</div>')
    shocked = ss.get("price_shock", False)
    label = "ფასის შოკი: გამორთვა" if shocked else "ფასის შოკი: „ლაგოდეხი\" 239₾ → 289₾"
    if st.button(label, key="demo_shock", width="stretch",
                 help="მაღაზია ფასს ცვლის კალათის შემდეგ. Firewall გადახდამდე ახალ ფასს ამოწმებს."):
        try:
            price_shock(agent, not shocked)
            ss.price_shock = not shocked
        except Exception as exc:  # noqa: BLE001
            ss.error = friendly(exc)
        st.rerun()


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


def done_card(agent, s: Session) -> None:
    p = s.payment or {}
    cart = last_cart(s)
    rows = (cart_rows(cart) if cart else []) + [("შეკვეთა", f"<code>{esc(p.get('order_id'))}</code>")]
    refunded = p.get("refunded_total")
    if refunded:
        rows.append(("დაბრუნდა", f"<b>{gel(refunded)}</b>"))
    with st.container(key="card_done"):
        title = "↩️ თანხა დაბრუნდა" if p.get("status") == "refunded" else "✅ გადახდილია"
        md(f'<div class="ag-title">{title}</div>')
        md(f'<div class="ag-amount">{gel(p.get("amount"))}</div>')
        kv(rows)
        if p.get("status") == "captured":
            st.caption("ბარათიდან ჩამოიჭრა მხოლოდ ეს თანხა, დაბლოკილის დანარჩენი ნაწილი თავისუფლდება. "
                       "მაღაზია მიმღებს მიწოდებამდე დაუკავშირდება.")
            if agent is not None and st.button("ზომა არ მოერგო? თანხის დაბრუნება", key="refund_ask"):
                act(agent.send, REFUND_TEXT, user_text=REFUND_TEXT)
        else:
            st.caption("Firewall-მა შეამოწმა, რომ დასაბრუნებელი თანხა გადახდილს არ აჭარბებს. "
                       "ბარათზე ბანკის წესით ბრუნდება.")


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
            ptone = ("ok" if ps == "captured" else "warn" if ps == "requires_human"
                     else "info" if ps in {"refunded", "partially_refunded"} else "block")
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


def sidebar(agent, s: Session) -> None:
    with st.sidebar:
        if st.button("＋ ახალი საუბარი", key="new_chat", width="stretch", type="primary"):
            for key in ("session", "chat", "error"):
                st.session_state.pop(key, None)
            st.rerun()
        st.write("")
        if agent is not None:
            demo_panel(agent)
            st.write("")
        md('<div class="ag-h">სერვისები</div>')
        md("".join(f'<div class="ag-svc"><i class="{"" if ok else "off"}"></i>{esc(name)}</div>'
                   for name, ok in health().items()))
        st.write("")
        st.caption(f"გადახდის რეჟიმი: `{config.preauth_mode()}` · TBC: `{config.env('TBC_MODE', 'mock')}`")
        if s.trace_id:
            st.caption(f"trace: `{s.trace_id}`")


# ---------- გვერდი ----------

def main() -> None:
    st.set_page_config(page_title="Agent Guard", page_icon="🛡️", layout="wide")
    md(CSS)
    init_state()
    ss = st.session_state
    s: Session = ss.session
    agent = ss.agent

    landing = config.env("LANDING_URL", "http://127.0.0.1:8000")
    md('<div class="ag-top"><div class="ag-logo"><span class="m">🛡️</span>Agent Guard</div>'
       '<span class="ag-tag">Sandbox · რეალური ფული არ გამოიყენება</span><div class="sp"></div>'
       f'<a class="home" href="{esc(landing)}" target="_self">← მთავარი გვერდი</a></div>')
    sidebar(agent, s)
    if not ss.chat and agent is not None:  # ცარიელი საუბარი: მხოლოდ მისალმება, ზედმეტი პანელების გარეშე
        welcome(agent)
        if ss.error:
            st.error(ss.error)
    else:
        conversation(agent, s)

    text = st.chat_input("რა გინდათ იყიდოთ?", disabled=agent is None or bool(s.pending))
    if text and agent is not None:
        act(agent.send, text, user_text=text)


def conversation(agent, s: Session) -> None:
    ss = st.session_state
    steps_bar(s)
    left, right = st.columns([3, 2], gap="large")
    with left:
        for role, text in ss.chat:
            with st.chat_message(role, avatar="🛡️" if role == "assistant" else "🙂"):
                st.markdown(text)
        firewall_alerts(s)
        if paid(s):
            done_card(agent, s)
        pending_card(agent, s)
        if ss.error:
            st.error(ss.error)
    with right:
        status_panel(s)
        timeline_panel(s)


if __name__ == "__main__":
    main()
