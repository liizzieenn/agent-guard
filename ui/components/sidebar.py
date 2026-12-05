"""მარცხენა ზოლი (მხოლოდ შესულს): ვინ არის შესული და გასვლა, „ახალი საუბარი", მისი საუბრების ისტორია
ბაზიდან და სისტემის მდგომარეობის ერთი ხაზი. სტილი: styles/sidebar.css."""
import streamlit as st

from common import config
from ui import history
from ui.components.demo import demo_panel
from ui.format import tbilisi_time
from ui.markup import esc, initial, md, pill
from ui.state import health, open_chat, require_user, reset, sign_out

AGENT_PAGE = "pages/agent.py"
LOGIN_PAGE = "pages/login.py"
STATUS = {"paid": ("გადახდილია", "ok"), "waiting": ("ელოდება დასტურს", "warn"),
          "cancelled": ("გაუქმდა", "info"), "open": ("საუბარი", "info")}


def _user() -> None:
    user = require_user()
    with st.container(key="me"):
        md(f'<div class="ag-me"><span class="ag-avatar sm">{initial(user.name)}</span>'
           f'<div><div class="n">{esc(user.name)}</div><div class="e">{esc(user.email)}</div></div></div>')
        if st.button("გასვლა", key="logout", icon=":material/logout:"):
            sign_out()
            st.switch_page(LOGIN_PAGE)


def _history() -> None:
    ss = st.session_state
    md('<div class="ag-h">ისტორია</div>')
    chats = history.list_chats(require_user().id)
    if not chats:
        md('<div class="ag-hist-empty">აქ გამოჩნდება თქვენი საუბრები.</div>')
        return
    selected = ss.view or ss.chat_id
    for chat in chats:
        state = "on" if chat.id == selected else "off"  # CSS: .st-key-hist_on_… = გახსნილი საუბარი
        with st.container(key=f"hist_{state}_{chat.id}"):
            if st.button(chat.title, key=f"chat_{chat.id}", width="stretch"):
                open_chat(chat.id)
                st.switch_page(AGENT_PAGE)
            label, tone = STATUS.get(chat.status, STATUS["open"])
            md(f'<div class="ag-hist-meta">{pill(label, tone)}<span>{esc(tbilisi_time(chat.updated_at))}</span></div>')


def _health() -> None:
    """ყველაფერი რიგზეა → ერთი მწვანე ხაზი; თუ არა → რომელი სერვისი არ პასუხობს."""
    down = [name for name, ok in health().items() if not ok]
    with st.container(key="health"):
        if not down:
            md('<div class="ag-health"><span class="ag-dot ok"></span>ყველა სისტემა მუშაობს</div>')
            return
        md(f'<div class="ag-health down"><span class="ag-dot down"></span>{len(down)} სერვისი არ პასუხობს</div>'
           + "".join(f'<div class="ag-health-item">{esc(name)}</div>' for name in down))


def sidebar() -> None:
    with st.sidebar:
        _user()
        if st.button("ახალი საუბარი", key="new_chat", icon=":material/add:", width="stretch"):
            reset()
            st.switch_page(AGENT_PAGE)
        _history()
        if st.session_state.get("agent") is not None:
            demo_panel(st.session_state.agent)
        _health()
        landing = config.env("LANDING_URL", "http://127.0.0.1:8080")
        md(f'<a class="ag-landing" href="{esc(landing)}" target="_self">← მთავარი გვერდი (landing)</a>')
