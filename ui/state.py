"""სესია და აგენტი: შესვლა, აგენტის შექმნა, სერვისების შემოწმება, ქმედების შესრულება, ისტორია, შეცდომები.

st.session_state: user (auth.User ან None), token (cookie-ს მნიშვნელობა), session (Session), chat ([(role, text)]),
error, agent, chat_id (ბაზაში), view (ისტორიიდან გახსნილი საუბრის id ან None, როცა მიმდინარე საუბარი ჩანს),
cookie_js (cookie-ს ჩასაწერი სკრიპტი, რომელიც ერთ დოკუმენტში ჩაწერას არ იმეორებს).

შესვლა გადატვირთვის შემდეგაც რჩება: token ბრაუზერის cookie-შია (ag_session), ახალი Streamlit-სესია მას
st.context.cookies-დან კითხულობს და მომხმარებელს ბაზაში პოულობს (ui/auth.py). ბოლო დაუსრულებელი საუბარიც
ბაზიდან გრძელდება.
"""
import asyncio
import json
import re
import secrets
import sqlite3
from collections.abc import Callable
from typing import Any

import anthropic
import httpx
import streamlit as st

from agent.clients import ToolError
from agent.loop import Session
from common import config
from common.merchants import MERCHANTS, merchant_urls
from common.redact import redact_cards
from ui import addresses, auth, history, personal_data, store_accounts, stores
from ui.format import ORDER_DONE
from ui.receipts import receipt_key, remember_receipt

COOKIE = "ag_session"
# Current web rollout: search access only, not a change to checkout or store registration.
SEARCH_MERCHANT_IDS = ("store_main",)


def build_agent():
    from agent.cli import build_agent as build
    return build(user_data=personal_data.AgentData(), merchant_ids=SEARCH_MERCHANT_IDS)


@st.cache_data(ttl=5, show_spinner=False)
def health() -> dict[str, bool]:
    urls = {"Mandate service": config.env("MANDATE_URL", "http://127.0.0.1:8001") + "/health",
            "Firewall": config.env("FIREWALL_URL", "http://127.0.0.1:8002") + "/health",
            "Payment adapter": config.env("PAYMENT_URL", "http://127.0.0.1:8003") + "/health"}
    urls |= {f"მაღაზია „{MERCHANTS[mid]['name_ka']}“": url for mid, url in merchant_urls().items()
             if mid in SEARCH_MERCHANT_IDS}
    out = {}
    for name, url in urls.items():
        try:
            httpx.get(url, timeout=0.4)
            out[name] = True  # MCP endpoint GET-ზე 4xx-ს აბრუნებს, მთავარია, რომ პასუხობს
        except httpx.HTTPError:
            out[name] = False
    return out


def friendly(exc: Exception) -> str:
    summary = str(exc)
    if "422" in summary and "payment_method" in summary and "solana_devnet" in summary:
        return "Solana-ს მეთოდი ამ სერვისმა ვერ მიიღო. შეკვეთა არ გაფორმებულა; სცადეთ მეთოდის ხელახლა არჩევა."
    if isinstance(exc, httpx.ConnectError):
        return "ერთ-ერთი სერვისი არ პასუხობს. გაუშვით `./scripts/run_all.sh` და სცადეთ თავიდან."
    if isinstance(exc, ToolError):
        return f"სერვისმა უარი თქვა: {exc}"
    if isinstance(exc, anthropic.APIError):
        return "აგენტმა პასუხი ვერ დაასრულა. შეგიძლიათ იმავე საუბარში ხელახლა სცადოთ."
    name = type(exc).__name__
    if "Authentication" in name or "api_key" in str(exc).lower():
        return "Claude API-ის გასაღები არ მუშაობს. შეამოწმეთ `ANTHROPIC_API_KEY` `.env`-ში."
    return f"შეცდომა: {name}: {exc}"


# ---------- შესვლა და cookie ----------

def _cookie_token() -> str | None:
    try:
        token = st.context.cookies.get(COOKIE)
    except Exception:  # noqa: BLE001 — AppTest-ში cookie-ები არ არის
        return None
    return token if isinstance(token, str) else None


def cookie_script(token: str | None) -> str:
    """ბრაუზერში token-ის ჩაწერა SESSION_DAYS დღით (None: წაშლა). HTTPS-ზე Secure-იც ემატება."""
    if token is not None and not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise ValueError("Invalid session token format")
    age = auth.SESSION_DAYS * 86400 if token else 0
    pair = json.dumps(f"{COOKIE}={token or ''}")
    event = json.dumps(secrets.token_hex(12))
    applied = "parts().includes(pair)" if token else '!parts().some(v => v.startsWith("ag_session="))'
    return (
        "<script>(() => {"
        f"const event = {event}; const pair = {pair};"
        "const writes = window.__agentGuardCookieWrites ||= new Set();"
        "if (writes.has(event)) return;"
        "const parts = () => document.cookie.split(';').map(v => v.trim());"
        f'document.cookie = pair + "; Path=/; Max-Age={age}; SameSite=Strict" '
        '+ (location.protocol === "https:" ? "; Secure" : "");'
        f'if ({applied}) writes.add(event);'
        "})();</script>"
    )


def current_user() -> auth.User | None:
    return st.session_state.get("user")


def require_user() -> auth.User:
    """დახურული გვერდებისთვის, frame()-ის შემდეგ: იქ მომხმარებელი ყოველთვის არის."""
    user = current_user()
    if user is None:
        raise RuntimeError("შესვლა საჭიროა")
    return user


def sign_in(user: auth.User) -> None:
    """შესვლა ან რეგისტრაცია: ახალი სესია ბაზაში, token cookie-ში, ახალი საუბარი."""
    ss = st.session_state
    ss.user, ss.token = user, auth.start_session(user.id)
    ss.cookie_js = cookie_script(ss.token)
    reset()


def sign_out() -> None:
    ss = st.session_state
    auth.end_session(ss.get("token"))
    ss.user, ss.token = None, None
    ss.cookie_js = cookie_script(None)
    ss.pop("agent_guard_plugin_sku", None)
    reset()


def refresh_user() -> None:
    """სახელის შეცვლის შემდეგ: მომხმარებელი ბაზიდან თავიდან."""
    ss = st.session_state
    ss.user = auth.user_for_token(ss.get("token")) or ss.user


# ---------- სესია და საუბარი ----------

def init_state() -> None:
    ss = st.session_state
    if "user" not in ss:  # ახალი ჩანართი ან გადატვირთვა: შესვლა cookie-დან
        token = _cookie_token()
        ss.user = auth.user_for_token(token)
        ss.token = token if ss.user else None
        if ss.user:
            _resume_latest()
    if "session" not in ss:
        reset()
    if "agent" not in ss:
        try:
            ss.agent = build_agent()
        except Exception as exc:  # noqa: BLE001 — მაგ. ANTHROPIC_API_KEY აკლია
            ss.agent, ss.error = None, friendly(exc)


def reset(*, select: bool = False) -> None:
    """„ახალი საუბარი": სესია და ჩატი თავიდან, აგენტი და მომხმარებელი რჩება."""
    ss = st.session_state
    user = current_user()
    ss.session, ss.chat, ss.error = Session(user_id=user.id if user else "u_demo"), [], None
    ss.chat_id, ss.view = history.new_id(), None
    if select and user:
        try:
            history.select_chat(user.id, ss.chat_id)
        except (sqlite3.Error, OSError):
            ss.error = "ახალი საუბარი დაიწყო, მაგრამ განახლებისთვის მისი არჩევანი ვერ შევინახე."


def open_chat(chat_id: str) -> None:
    """ისტორიიდან: მიმდინარე საუბარი ჩვეულებრივ იხსნება, სხვა ჯერ სანახავად (გაგრძელება: continue_chat)."""
    ss = st.session_state
    ss.view = None if chat_id == ss.chat_id else chat_id


def continue_chat(chat_id: str, *, select: bool = True) -> bool:
    """შენახული საუბარი ხდება მიმდინარე: ჩატი, ბარათები და აგენტის მეხსიერება ბაზიდან."""
    ss = st.session_state
    user = current_user()
    saved = history.get_chat(user.id, chat_id) if user else None
    if user is None or saved is None:
        return False
    if select:
        history.select_chat(user.id, saved.id)
    saved.session.user_id = user.id
    ss.session, ss.chat, ss.error = saved.session, list(saved.messages), None
    ss.chat_id, ss.view = saved.id, None
    return True


def _resume_latest() -> None:
    """გადატვირთვისას აქტიური არჩევანი რჩება, თუნდაც საუბარი ცარიელი იყოს."""
    ss = st.session_state
    active = history.active_chat_id(ss.user.id)
    if active:
        if not continue_chat(active, select=False):
            reset()
            ss.chat_id = active
        return
    # მონაცემები, რომელიც აქტიური არჩევანის დამატებამდე იყო შენახული.
    latest = history.latest_chat(ss.user.id)
    if latest and latest.status in ("open", "waiting"):
        continue_chat(latest.id, select=False)


def persist() -> None:
    """მიმდინარე საუბრის შენახვა ბაზაში. ბაზის შეცდომა ჩატს არ აჩერებს."""
    ss = st.session_state
    user = current_user()
    if user is None:
        return
    try:
        history.save(user.id, ss.chat_id, ss.chat, ss.session)
    except (sqlite3.Error, OSError, PermissionError) as exc:
        ss.error = f"საუბარი ისტორიაში ვერ შეინახა: {exc}"


def verify_mandate(doc: dict) -> dict | None:
    """Mandate service-ის /mandates/verify. None: აგენტი ან სერვისი მიუწვდომელია."""
    agent = st.session_state.get("agent")
    if agent is None:
        return None
    try:
        return agent.guard.verify_mandate(doc)
    except (httpx.HTTPError, ToolError, ValueError):
        return None


def sync_user_data() -> None:
    """აგენტს ბაზიდან: სანდო მაღაზიები, შენახული მისამართები და მაღაზიების ანგარიშები (სხვა გვერდზე
    შეცვლილიც მაშინვე მოქმედებს). ანგარიშების სესიები მხოლოდ მეხსიერებაშია: Session-ის ამ ველს history არ ინახავს."""
    user = current_user()
    if user is not None:
        s = st.session_state.session
        s.trusted = stores.trusted_ids(user.id)
        s.removed_stores = stores.removed_ids(user.id)
        s.saved_addresses = [a.for_agent() for a in addresses.for_user(user.id)]
        s.store_accounts = store_accounts.tokens(user.id)


def remember_address() -> None:
    """დადასტურებული მიზნის მისამართი „ჩემს მისამართებში" (მეორე ყიდვისას აგენტი შესთავაზებს)."""
    user, s = current_user(), st.session_state.session
    if (user is None or not s.remember_delivery or not s.intent
            or not s.intent.get("approved_by") or not s.intent.get("ship_to")):
        return
    if st.session_state.get("remembered_intent") == s.intent["id"]:
        return
    try:
        addresses.remember(user.id, s.intent["ship_to"])
        st.session_state.remembered_intent = s.intent["id"]
    except addresses.AddressError:
        pass  # მანდატის მისამართი უკვე შემოწმებულია; ასეთი შემთხვევა პრაქტიკულად არ ხდება



def queue_chat_action(fn: Callable[..., Any], args: tuple, text: str, chat_id: str) -> None:
    """Capture one click before rendering; never add payment or approval actions here."""
    ss = st.session_state
    if (ss.get("chat_id") != chat_id or ss.get("view") or ss.get("queued_chat_action")
            or (ss.session.pending and ss.session.pending.get("kind") not in {"budget_confirm", "repeat_confirm"}) or not text.strip()):
        return
    visible, _ = redact_cards(text)
    ss.queued_chat_action = (chat_id, fn, args, visible)


def queued_chat_action():
    item = st.session_state.pop("queued_chat_action", None)
    if item is not None and item[0] == st.session_state.get("chat_id"):
        return item[1:]
    return None


def act(fn: Callable[..., Any], *args: Any, user_text: str | None = None) -> None:
    """აგენტის ასინქრონული ქმედება → პასუხი ჩატში → გადახატვა."""
    ss = st.session_state
    sync_user_data()
    previous_receipt = receipt_key(ss.session.payment)
    remember_receipt(ss.session, ss.chat)
    ss.error = None
    if user_text:
        visible, _ = redact_cards(user_text)
        ss.chat.append(("user", visible))
        persist()
    try:
        with st.spinner("აგენტი მუშაობს…"):
            reply = asyncio.run(fn(ss.session, *args))
        if reply:
            ss.chat.append(("assistant", reply))
    except Exception as exc:  # noqa: BLE001 — ნებისმიერი შეცდომა ჩატის ქვეშ ჩანს
        ss.error = friendly(exc)
    remember_receipt(ss.session, ss.chat, previous_key=previous_receipt, new_turn=True)
    remember_address()
    persist()
    st.rerun()


def last_cart(s: Session) -> dict | None:
    return list(s.carts.values())[-1] if s.carts else None


def paid(s: Session) -> bool:
    """გადახდილია / შეკვეთილია (კურიერთან) / თანხა დაბრუნდა: „დასრულებულის" ბარათი ჩანს."""
    return bool(s.payment and s.payment.get("status") in ORDER_DONE | {"partially_refunded", "refunded", "refund_requested", "cancelled"})
