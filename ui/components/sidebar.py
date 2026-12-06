"""მარცხენა ზოლი (მხოლოდ შესულს): ვინ არის შესული და გასვლა, „ახალი საუბარი", მისი საუბრების ისტორია
ბაზიდან. სტილი: styles/sidebar.css."""
import streamlit as st

from ui import history
from ui.format import tbilisi_time
from ui.markup import esc, initial, md, pill
from ui.state import open_chat, require_user, reset, sign_out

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


def sidebar() -> None:
    with st.sidebar:
        with st.container(key="sidebar_home"):
            st.page_link("pages/landing.py", label="მთავარ გვერდზე", icon=":material/arrow_back:", width="stretch")
        _user()
        if st.button("ახალი საუბარი", key="new_chat", icon=":material/add:", width="stretch"):
            reset(select=True)
            st.switch_page(AGENT_PAGE)
        _history()
