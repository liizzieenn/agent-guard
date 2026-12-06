"""Capture a product link through login; never submit a draft on page load."""
import streamlit as st

from common.plugin_handoff import SKU_PARAMETER, plugin_sku
from ui.state import act, current_user

SESSION_KEY = "agent_guard_plugin_sku"


def capture_plugin_offer() -> None:
    if SKU_PARAMETER in st.query_params:
        values = st.query_params.get_all(SKU_PARAMETER)
        sku = plugin_sku(values[0]) if len(values) == 1 else None
        if sku:
            st.session_state[SESSION_KEY] = sku
        else:
            st.session_state.pop(SESSION_KEY, None)
        del st.query_params[SKU_PARAMETER]


def plugin_checkout_panel() -> None:
    ss = st.session_state
    sku = plugin_sku(ss.get(SESSION_KEY))
    if not sku or current_user() is None:
        return
    agent = ss.get("agent")
    session = ss.session
    blocked = (not agent or ss.get("view") or ss.get("queued_chat_action") or session.pending
               or session.intent_status in {"active", "awaiting_funds"})
    with st.container(border=True):
        st.markdown("**ChatGPT-დან არჩეული ნივთი**")
        st.caption(f"{sku} · შეკვეთის გახსნა არ ნიშნავს ყიდვას. ფასს და ხელმისაწვდომობას თავიდან შევამოწმებთ.")
        if blocked:
            st.caption("ჯერ გახსენით მოქმედი ჩატი ან დაასრულეთ მიმდინარე შეკვეთა.")
        left, right = st.columns([3, 1])
        if left.button("შეკვეთის დეტალების გახსნა", type="primary", disabled=bool(blocked), key="plugin_open"):
            ss.pop(SESSION_KEY, None)
            act(agent.start_plugin_checkout, sku, user_text=f"ChatGPT-დან არჩეული ნივთი: {sku}")
        if right.button("დახურვა", key="plugin_dismiss"):
            ss.pop(SESSION_KEY, None)
            st.rerun()
