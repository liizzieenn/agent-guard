"""მარცხენა ზოლი: „ახალი საუბარი", საუბრების ისტორია ბაზიდან და სისტემის მდგომარეობის ერთი ხაზი.
სტილი: styles/sidebar.css."""
import streamlit as st

from ui import history
from ui.format import tbilisi_time
from ui.markup import esc, md, pill
from ui.state import health, open_chat, reset

AGENT_PAGE = "pages/agent.py"
STATUS = {"paid": ("გადახდილია", "ok"), "waiting": ("ელოდება დასტურს", "warn"),
          "cancelled": ("გაუქმდა", "info"), "open": ("საუბარი", "info")}


def _history() -> None:
    ss = st.session_state
    md('<div class="ag-h">ისტორია</div>')
    chats = history.list_chats()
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
        if st.button("ახალი საუბარი", key="new_chat", icon=":material/add:", width="stretch"):
            reset()
            st.switch_page(AGENT_PAGE)
        _history()
        _health()
