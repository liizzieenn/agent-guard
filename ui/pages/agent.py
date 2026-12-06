"""გვერდი „აგენტი": ჩატი, დასტურის ბარათები, მანდატი და „რა ხდება შიგნით".

ორი რეჟიმი:
  მიმდინარე საუბარი          ss.view is None: ჩატი ღიაა, ბარათებს ღილაკები აქვს
  შენახული საუბარი ისტორიიდან  ss.view = chat_id: სანახავად, ბაზიდან (ui/history.py); „გაგრძელება" მას
                              ისევ მიმდინარედ აქცევს (ui/state.py: continue_chat)
"""
import streamlit as st

from agent.loop import Session
from common.redact import redact_cards
from ui import history
from ui.components.cards import action_cards
from ui.components.demo import demo_panel, welcome
from ui.components.feed import firewall_feed
from ui.components.frame import frame
from ui.components.header import hero, steps_bar
from ui.components.icons import icon
from ui.components.mandate import voucher
from ui.format import tbilisi_time
from ui.state import act, continue_chat, require_user

AVATARS = {"user": ":material/person:", "assistant": ":material/shield:"}


def conversation(messages: list[tuple[str, str]], s: Session, agent):
    """ნაბიჯები, ჩატი და ბარათები მარცხნივ, მანდატი და ფიდი მარჯვნივ. აბრუნებს მარცხენა სვეტს."""
    steps_bar(s)
    left, right = st.columns([3, 2], gap="large")
    with left:
        for role, text in messages:
            with st.chat_message(role, avatar=AVATARS.get(role)):
                st.markdown(text)
        action_cards(agent, s)
    with right:
        voucher(s)
        firewall_feed(s)
    return left


def live() -> None:
    ss = st.session_state
    agent = ss.agent
    if not ss.chat and agent is not None and not ss.session.pending:
        welcome(agent)  # ცარიელი საუბარი: სამი დემო სცენარი და მაგალითი
        if ss.error:
            st.error(ss.error)
    else:
        left = conversation(ss.chat, ss.session, agent)
        with left:
            if ss.error:
                st.error(ss.error)
    text = st.chat_input("რა გინდათ იყიდოთ?", disabled=agent is None or bool(ss.session.pending))
    if text and agent is not None:
        shown, _ = redact_cards(text)  # ბარათის ნომერი არც ჩატის ისტორიაში ინახება
        act(agent.send, text, user_text=shown)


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


frame()
hero()
if st.session_state.get("agent") is not None:
    demo_panel(st.session_state.agent)
if st.session_state.get("view"):
    archived(st.session_state.view)
else:
    live()
