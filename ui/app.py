"""Agent Guard — Streamlit UI (დემო). გაშვება: python -m streamlit run ui/app.py

მარცხნივ ჩატი აგენტთან, მარჯვნივ დასტურის ბარათები (მიზანი / კალათა / გადახდა) და Firewall-ის ჟურნალი.
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # `streamlit run ui/app.py` ფესვიდან

import httpx
import streamlit as st

from agent.cli import NO_KEY_KA, build_agent, has_credentials
from agent.loop import Session
from common.config import env

st.set_page_config(page_title="Agent Guard", page_icon="🛡️", layout="wide")

SERVICES = {
    "Mandate": env("MANDATE_URL", "http://127.0.0.1:8001"),
    "Firewall": env("FIREWALL_URL", "http://127.0.0.1:8002"),
    "Payment": env("PAYMENT_URL", "http://127.0.0.1:8003"),
    "Audit": env("AUDIT_URL", "http://127.0.0.1:8004"),
}
MERCHANT_NAMES = {"store_a": "პატარა მთა", "store_b": "ზამთრის ბაზა"}
EXAMPLE = "შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე, პარასკევამდე უნდა მოვიდეს"


def gel(m: dict | None) -> str:
    if not m:
        return "—"
    v = m["amount_minor"] / 100
    return (f"{v:.0f}" if v == int(v) else f"{v:.2f}") + "₾"


def health(url: str) -> bool:
    try:
        return httpx.get(f"{url}/health", timeout=0.7).status_code == 200
    except httpx.HTTPError:
        return False


# ---------- მდგომარეობა ----------

def reset() -> None:
    st.session_state.session = Session()
    st.session_state.chat = []
    st.session_state.error = None


if "session" not in st.session_state:
    reset()
if "agent" not in st.session_state:
    st.session_state.agent = build_agent() if has_credentials() else None

s: Session = st.session_state.session
agent = st.session_state.agent


def run(coro_fn, *args, user_text: str | None = None) -> None:
    """აგენტის მოქმედება + შედეგის ჩატში ჩაწერა. შეცდომა traceback-ის ნაცვლად ქართულად."""
    if user_text:
        st.session_state.chat.append(("user", user_text))
    try:
        with st.spinner("აგენტი ფიქრობს..."):
            reply = asyncio.run(coro_fn(s, *args))
        if reply:
            st.session_state.chat.append(("assistant", reply))
        st.session_state.error = None
    except httpx.ConnectError:
        st.session_state.error = "სერვისს ვერ დავუკავშირდი. გაშვებულია scripts\\run_all.ps1?"
    except Exception as e:  # noqa: BLE001 — დემოზე UI არ უნდა დაეცეს
        st.session_state.error = f"შეცდომა: {type(e).__name__}: {e}"


# ---------- გვერდითი პანელი ----------

with st.sidebar:
    st.header("🛡️ Agent Guard")
    st.caption("ქართული სავაჭრო აგენტი ხელმოწერილი მანდატებით და დამოუკიდებელი Firewall-ით.")
    st.subheader("სერვისები")
    for name, url in SERVICES.items():
        st.write(("🟢 " if health(url) else "🔴 ") + name)
    st.divider()
    if st.button("🔄 ახალი საუბარი", use_container_width=True):
        reset()
        st.rerun()
    st.caption("გადახდა: mock / TBC sandbox. რეალური ფული არ გამოიყენება.")

if agent is None:
    st.error(NO_KEY_KA)
    st.stop()

chat_col, side_col = st.columns([3, 2], gap="large")

# ---------- დასტურის ბარათები ----------

def intent_card(intent: dict, pending: bool) -> None:
    c = intent["constraints"]
    with st.container(border=True):
        st.markdown(("### 📝 მიზანი — დაადასტურეთ" if pending else "### ✅ მიზანი დადასტურებულია"))
        st.caption(f"„{intent['natural_language_ka']}\"")
        hints = c.get("item_hints", {})
        rows = {
            "რა": hints.get("query_ka", "—"),
            "ზომა": hints.get("size", "—"),
            "ბიუჯეტი (მიწოდების ჩათვლით)": gel(c["max_total"]),
            "მაქს. რაოდენობა": str(c["max_items"]),
            "მაღაზიები": ", ".join(MERCHANT_NAMES.get(m, m) for m in c["allowed_merchants"]),
            "მიწოდება მდე": (c.get("deliver_by") or "—")[:10],
            "მოქმედებს მდე": intent["expires_at"].replace("T", " ").replace("Z", " UTC"),
        }
        st.table({"პარამეტრი": list(rows), "მნიშვნელობა": list(rows.values())})
        if pending:
            a, b = st.columns(2)
            if a.button("✅ ვადასტურებ", key="ok_intent", type="primary", use_container_width=True):
                run(agent.approve_intent, True)
                st.rerun()
            if b.button("✖ უარყოფა", key="no_intent", use_container_width=True):
                run(agent.approve_intent, False)
                st.rerun()
        else:
            st.caption(f"🔏 ხელმოწერა: HMAC-SHA256 · {intent['signature']['kid']} · {intent['id']}")


def cart_card(p: dict) -> None:
    cart = p["cart"]
    with st.container(border=True):
        st.markdown("### 🛒 კალათა საჭიროებს თქვენს დასტურს")
        for it in cart["items"]:
            st.write(f"**{it['title_ka']}** · ზომა {it.get('attributes', {}).get('size', '—')} · "
                     f"{it['quantity']} ც · {gel(it['unit_price'])}")
        st.write(f"მაღაზია: **{cart['merchant']['name_ka']}** · მიწოდება {gel(cart['shipping']['amount'])}, "
                 f"{cart['shipping']['eta']}")
        st.metric("სულ", gel(cart["total"]))
        for r in p.get("reasons", []):
            st.warning(r["detail_ka"])
        a, b = st.columns(2)
        if a.button("✅ ვადასტურებ", key="ok_cart", type="primary", use_container_width=True):
            run(agent.decide_cart, True)
            st.rerun()
        if b.button("✖ უარყოფა", key="no_cart", use_container_width=True):
            run(agent.decide_cart, False)
            st.rerun()


def payment_card(p: dict) -> None:
    d = p["decision"]
    hp = d.get("human_prompt") or {}
    with st.container(border=True):
        st.markdown(f"### 💳 {hp.get('title_ka') or 'Firewall ითხოვს თქვენს დასტურს'}")
        if hp.get("body_ka"):
            st.write(hp["body_ka"])
        st.info(d.get("explanation_ka") or "")
        for r in d.get("reasons", []):
            st.warning(r.get("detail_ka", r.get("code", "")))
        a, b = st.columns(2)
        if a.button("✅ გადავიხდი", key="ok_pay", type="primary", use_container_width=True):
            run(agent.decide_payment, True)
            st.rerun()
        if b.button("✖ არა", key="no_pay", use_container_width=True):
            run(agent.decide_payment, False)
            st.rerun()


def payment_done(pay: dict) -> None:
    with st.container(border=True):
        st.markdown("### 💚 გადახდა შესრულდა")
        st.write(f"სტატუსი: **{pay.get('status')}** · რეჟიმი: {pay.get('mode', '—')} · {pay.get('payment_id', '')}")
        if pay.get("amount"):
            st.metric("თანხა", gel(pay["amount"]))


# ---------- Firewall-ის ჟურნალი ----------

def firewall_log() -> None:
    st.markdown("### 🧱 Firewall-ის ჟურნალი")
    rows = []
    for e in s.events:
        if e["kind"] == "firewall_blocked":
            ev = "; ".join(f.get("evidence", "") for f in e.get("findings", [])) or "საეჭვო ინსტრუქცია"
            rows.append(("🛑", f"დაიბლოკა {MERCHANT_NAMES.get(e['merchant_id'], e['merchant_id'])} · {e['sku']}", ev))
        elif e["kind"] == "firewall_decision":
            icon = {"allow": "✅", "ask_human": "✋", "block": "🛑"}.get(e["verdict"], "•")
            why = "; ".join(r.get("detail_ka", r.get("code", "")) for r in e.get("reasons", []))
            rows.append((icon, f"გადახდის გადაწყვეტილება: {e['verdict']}", why))
        elif e["kind"] == "tool" and e["error"]:
            rows.append(("⚠️", f"უარი: {e['name']}", e["output"].get("error", "")))
    if not rows:
        st.caption("ჯერ ჩანაწერი არ არის.")
    for icon, title, detail in reversed(rows):
        st.markdown(f"{icon} **{title}**" + (f"  \n<small>{detail}</small>" if detail else ""),
                    unsafe_allow_html=True)
    with st.expander(f"აგენტის ყველა ნაბიჯი ({sum(e['kind'] == 'tool' for e in s.events)})"):
        for e in s.events:
            if e["kind"] == "tool":
                st.markdown(f"**{'⚠️' if e['error'] else '🔧'} {e['name']}**")
                st.code(json.dumps(e["input"], ensure_ascii=False), language="json")


with side_col:
    if s.pending and s.pending["kind"] == "intent":
        intent_card(s.pending["intent"], pending=True)
    elif s.intent and s.intent.get("status") == "active":
        intent_card(s.intent, pending=False)
    if s.pending and s.pending["kind"] == "cart":
        cart_card(s.pending)
    if s.pending and s.pending["kind"] == "payment":
        payment_card(s.pending)
    if s.payment:
        payment_done(s.payment)
    firewall_log()

# ---------- ჩატი ----------

with chat_col:
    st.title("🛍️ რა გნებავთ იყიდოთ?")
    if not st.session_state.chat:
        st.caption(f"მაგალითი: „{EXAMPLE}\"")
    for role, text in st.session_state.chat:
        with st.chat_message(role, avatar="🧑" if role == "user" else "🛡️"):
            st.markdown(text)
    if st.session_state.error:
        st.error(st.session_state.error)
    if s.pending:
        st.info("👉 აგენტი თქვენს დასტურს ელოდება (მარჯვნივ).")

prompt = st.chat_input("დაწერეთ თხოვნა ქართულად...", disabled=bool(s.pending))
if prompt:
    run(agent.send, prompt, user_text=prompt)
    st.rerun()
