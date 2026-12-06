"""გვერდი „აგენტი": ჩატი, დასტურის ბარათები, მანდატი და „რა ხდება შიგნით".

ორი რეჟიმი:
  მიმდინარე საუბარი          ss.view is None: ჩატი ღიაა, ბარათებს ღილაკები აქვს
  შენახული საუბარი ისტორიიდან  ss.view = chat_id: სანახავად, ბაზიდან (ui/history.py); „გაგრძელება" მას
                              ისევ მიმდინარედ აქცევს (ui/state.py: continue_chat)
"""
import streamlit as st

from agent.loop import Session, reply_reports_no_matches
from ui import history, service_shops
from ui.components.cards import action_cards, done_card, firewall_alerts
from ui.components.demo import welcome
from ui.components.feed import firewall_feed
from ui.components.frame import frame
from ui.components.header import hero, steps_bar
from ui.components.icons import icon
from ui.components.mandate import voucher
from ui.components.plugin_checkout import capture_plugin_offer, plugin_checkout_panel
from ui.components.product_recommendations import product_recommendations
from ui.components.quick_replies import display_reply, quick_replies
from ui.components.service_shop import service_offers
from ui.format import tbilisi_time
from ui.receipts import receipt_key, receipt_rows
from ui.state import act, continue_chat, queue_chat_action, queued_chat_action, require_user

AVATARS = {"user": ":material/person:", "assistant": ":material/shield:"}


@st.dialog("რა ხდება შიგნით", width="small")
def audit_dialog(s: Session) -> None:
    with st.container(height=430, border=False):
        voucher(s)
        firewall_alerts(s)
        firewall_feed(s)


def conversation(messages: list[tuple[str, str]], s: Session, agent, outgoing: str | None = None):
    """ჩატს მთავარი სივრცე ეკუთვნის; ტექნიკური ჟურნალი მხოლოდ ღილაკიდან იხსნება."""
    body = st.container(key="agent_chat_body")
    with body:
        with st.container(key="agent_audit_button"):
            if st.button("რა ხდება შიგნით", key="open_agent_audit", type="tertiary",
                         icon=":material/receipt_long:"):
                audit_dialog(s)
        steps_bar(s)
        anchored = {}
        for position, receipt in enumerate(receipt_rows(s, messages)):
            anchored.setdefault(receipt["after"], []).append((position, receipt))

        def render_receipts(after: int) -> None:
            for position, receipt in anchored.get(after, []):
                can_interact = not outgoing and not s.pending
                can_act = can_interact and receipt_key(s.payment) == receipt["key"]
                done_card(agent if can_act else None, s, receipt, key=f"card_done_{position}",
                          repeat_agent=agent if can_interact else None)

        render_receipts(0)
        for index, (role, text) in enumerate(messages):
            with st.chat_message(role, avatar=AVATARS.get(role)):
                st.markdown(display_reply(text) if role == "assistant" else text)
                if index == len(messages) - 1:
                    replies_slot = st.empty()
                    if not outgoing:
                        with replies_slot.container():
                            quick_replies(agent, messages, bool(s.pending))
            render_receipts(index + 1)
        # Overwrite the old action subtree at its exact path before starting a slow reply.
        action_slot = st.empty()
        if outgoing:
            # Keep the cards in place (read-only) so the reply above does not jump and photos stay
            with action_slot.container():
                product_recommendations(None, s)
            with st.chat_message("user", avatar=AVATARS["user"]):
                st.markdown(outgoing)
        else:
            with action_slot.container():
                # Older saved conversations may already contain candidates from a fuzzy search.
                latest = next((text for role, text in reversed(messages) if role == "assistant"), "")
                # „ჩქარა“ / Crypto Shop: ძებნის პასუხის ქვეშ შეკვეთის ღილაკები
                kind = service_shops.reply_kind(latest) if agent is not None and messages \
                    and messages[-1][0] == "assistant" else None
                if kind:
                    asked = next((text for role, text in reversed(messages) if role == "user"), "")
                    service_offers(kind, asked, len(messages))
                matches = not reply_reports_no_matches(latest)
                if matches:
                    product_recommendations(agent, s)
                action_cards(agent, s, show_catalog=matches)
    return body



def _submit_chat() -> None:
    ss = st.session_state
    text = ss.get("agent_message_input")
    if text and ss.get("agent"):
        queue_chat_action(ss.agent.send, (text,), text, ss.chat_id)


def live() -> None:
    ss = st.session_state
    queued = queued_chat_action()
    outgoing = queued[2] if queued else None
    agent = ss.agent
    dismiss_repeat = getattr(agent, "dismiss_redundant_repeat_form", None)
    if callable(dismiss_repeat):
        dismiss_repeat(ss.session, ss.chat)
    # Keep this placeholder at a stable position. A leaf delta immediately replaces
    # the previous welcome block and all its children while the websocket stays busy.
    welcome_slot = st.empty()
    if not ss.chat and agent is not None and not ss.session.pending and not queued:
        with welcome_slot.container():
            welcome()
            if ss.error:
                st.error(ss.error)
    else:
        body = conversation(ss.chat, ss.session, agent, outgoing)
        with body:
            if ss.error and not queued:
                st.error(ss.error)
    confirmation_prompt = {
        "budget_confirm": "მაწყობს / არ მაწყობს",
        "repeat_confirm": "კი, ვიყიდო / არა",
    }.get((ss.session.pending or {}).get("kind"))
    st.chat_input(confirmation_prompt or "რა გინდათ იყიდოთ?", key="agent_message_input", on_submit=_submit_chat,
                  disabled=agent is None or (bool(ss.session.pending) and not confirmation_prompt) or bool(queued))
    if queued:
        fn, args, visible = queued
        with body:
            act(fn, *args, user_text=visible)


def archived(chat_id: str) -> None:
    saved = history.get_chat(require_user().id, chat_id)
    if saved is None:  # წაშლილია ან სხვა ბაზაა
        st.session_state.view = None
        st.rerun()
        return
    with st.container(key="archive_bar"):
        info, resume, back = st.columns([3.4, 1.3, 1.5], vertical_alignment="center")
        info.markdown(f'<div class="ag-archive">{icon("archive")}<span>შენახული საუბარი · '
                      f'{tbilisi_time(saved.updated_at)}</span></div>', unsafe_allow_html=True)
        if resume.button("გაგრძელება", key="resume_chat", icon=":material/play_arrow:", width="stretch"):
            continue_chat(chat_id)
            st.rerun()
        if back.button("მიმდინარე საუბარი", key="back_live", icon=":material/arrow_back:", width="stretch"):
            st.session_state.view = None
            st.rerun()
    conversation(saved.messages, saved.session, None)


capture_plugin_offer()
frame()
hero()
plugin_checkout_panel()
if st.session_state.get("view"):
    archived(st.session_state.view)
else:
    live()
