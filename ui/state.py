"""სესია და აგენტი: აგენტის შექმნა, სერვისების შემოწმება, ქმედების შესრულება, ისტორია, გასაგები შეცდომები.

st.session_state: session (Session), chat ([(role, text)]), error, agent, chat_id (ბაზაში), view (ისტორიიდან
გახსნილი საუბრის id ან None, როცა მიმდინარე საუბარი ჩანს).
"""
import asyncio
import sqlite3
from collections.abc import Callable
from typing import Any

import httpx
import streamlit as st

from agent.clients import ToolError
from agent.loop import Session
from common import config
from common.merchants import MERCHANTS, merchant_urls
from ui import history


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
        ss.chat_id, ss.view = history.new_id(), None
    if "agent" not in ss:
        try:
            ss.agent = build_agent()
        except Exception as exc:  # noqa: BLE001 — მაგ. ANTHROPIC_API_KEY აკლია
            ss.agent, ss.error = None, friendly(exc)


def reset() -> None:
    """„ახალი საუბარი": სესია და ჩატი თავიდან, აგენტი რჩება."""
    for key in ("session", "chat", "error", "chat_id", "view"):
        st.session_state.pop(key, None)
    init_state()


def open_chat(chat_id: str) -> None:
    """ისტორიიდან: მიმდინარე საუბარი ჩვეულებრივ იხსნება, სხვა კი მხოლოდ სანახავად."""
    ss = st.session_state
    ss.view = None if chat_id == ss.chat_id else chat_id


def persist() -> None:
    """მიმდინარე საუბრის შენახვა ბაზაში. ბაზის შეცდომა ჩატს არ აჩერებს."""
    ss = st.session_state
    try:
        history.save(ss.chat_id, ss.chat, ss.session)
    except (sqlite3.Error, OSError) as exc:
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
    persist()
    st.rerun()


def last_cart(s: Session) -> dict | None:
    return list(s.carts.values())[-1] if s.carts else None


def paid(s: Session) -> bool:
    return bool(s.payment and s.payment.get("status") == "captured")
