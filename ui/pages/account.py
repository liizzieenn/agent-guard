"""გვერდი „ანგარიში": პროფილი, ჩემი მისამართები (შეცვლა, წაშლა), ჩემი მონაცემები (ნახვა, ჩამოტვირთვა, წაშლა),
გასვლა, ანგარიშის წაშლა.

ყველაფერი მხოლოდ შესული მომხმარებლის მონაცემებზე მუშაობს (ui/history.py, ui/auth.py: user_id-ით).
სტილი: styles/auth.css.
"""
import json
from dataclasses import asdict

import streamlit as st

from ui import (
    addresses,
    auth,
    history,
    payment_methods,
    personal_data,
    store_accounts,
    stores,
)
from ui.account_navigation import SETTINGS_PAGES
from ui.components.frame import frame
from ui.components.header import page_header
from ui.components.store_link import linked_stores
from ui.format import tbilisi_time
from ui.markup import esc, initial, md, pill
from ui.state import open_chat, refresh_user, require_user, reset, sign_out

AGENT_PAGE, LOGIN_PAGE = "pages/agent.py", "pages/login.py"
STATUS = {"paid": ("გადახდილია", "ok"), "waiting": ("ელოდება დასტურს", "warn"),
          "cancelled": ("გაუქმდა", "info"), "open": ("საუბარი", "info")}


def profile(user: auth.User) -> None:
    md(f'<div class="ag-profile"><span class="ag-avatar">{initial(user.name)}</span><div>'
       f'<div class="n">{esc(user.name)}</div><div class="e">{esc(user.email)}</div>'
       f'<div class="e">ანგარიში შეიქმნა: {esc(tbilisi_time(user.created_at))}</div></div></div>')
    with st.form("rename_form", border=False):
        name = st.text_input("სახელის შეცვლა", value=user.name, key="new_name")
        if st.form_submit_button("შენახვა", key="rename_submit"):
            try:
                auth.rename(user.id, name)
                refresh_user()
                st.rerun()
            except auth.AuthError as exc:
                st.error(str(exc))


def my_data(user: auth.User) -> None:
    md('<div class="ag-section">ჩემი მონაცემები</div>')
    chats = history.list_chats(user.id, limit=500)
    mandates = history.confirmed_mandates(user.id)
    cards = payment_methods.for_user(user.id)
    personal = personal_data.export(user.id)
    md(f'<div class="ag-note">ინახება: {len(chats)} საუბარი, {len(mandates)} დადასტურებული მანდატის ასლი და '
       f'{len(cards)} დემო ბარათის პროფილი, {len(personal["agent_preferences"])} პრეფერენცია და '
       f'{len(personal["saved_subscription_plans"])} სატესტო გამოწერის გეგმა. '
       'პაროლი ღია სახით არსად ინახება.</div>')
    st.download_button("ყველა მონაცემის ჩამოტვირთვა (JSON)", key="export",
                       data=json.dumps({"user": {"name": user.name, "email": user.email, "created_at": user.created_at},
                                        **history.export(user.id),
                                        **personal,
                                        "stores": [asdict(s) for s in stores.for_user(user.id)],
                                        "addresses": [asdict(a) for a in addresses.for_user(user.id)],
                                        "demo_payment_methods": [asdict(card) for card in cards],
                                        "linked_stores": [asdict(a) for a in store_accounts.for_user(user.id)]},
                                       ensure_ascii=False, indent=2),
                       file_name="agent-guard-data.json", mime="application/json", icon=":material/download:")
    if not chats:
        md('<div class="ag-empty">შენახული საუბარი ჯერ არ გაქვთ.</div>')
        return
    for chat in chats:
        label, tone = STATUS.get(chat.status, STATUS["open"])
        with st.container(key=f"row_{chat.id}"):
            text, view, drop = st.columns([5, 1, 1], vertical_alignment="center")
            text.markdown(f'<div class="ag-row"><b>{esc(chat.title)}</b><span>{pill(label, tone)}'
                          f'{esc(tbilisi_time(chat.updated_at))}</span></div>', unsafe_allow_html=True)
            if view.button("ნახვა", key=f"view_{chat.id}", width="stretch"):
                open_chat(chat.id)
                st.switch_page(AGENT_PAGE)
            if drop.button("წაშლა", key=f"del_{chat.id}", icon=":material/delete:", width="stretch"):
                history.delete_chat(user.id, chat.id)
                if chat.id == st.session_state.get("chat_id"):
                    reset()
                st.rerun()
    with st.expander("ყველა საუბრის წაშლა"):
        sure = st.checkbox("ვიცი, რომ საუბრები და მანდატების ასლები სამუდამოდ წაიშლება", key="sure_all")
        if st.button("ყველას წაშლა", key="delete_all", disabled=not sure, type="primary"):
            history.delete_all_chats(user.id)
            reset()
            st.rerun()


def danger_zone(user: auth.User) -> None:
    md('<div class="ag-section">ანგარიში</div>')
    if st.button("გასვლა", key="logout_account", icon=":material/logout:"):
        sign_out()
        st.switch_page(LOGIN_PAGE)
    with st.expander("ანგარიშის წაშლა"):
        md('<div class="ag-note">წაიშლება ანგარიში, ყველა საუბარი, მანდატების ასლები და შესვლის სესიები.</div>')
        with st.form("delete_account_form", border=False):
            password = st.text_input("დასადასტურებლად შეიყვანეთ პაროლი", type="password", key="delete_password")
            if st.form_submit_button("ანგარიშის წაშლა", key="delete_account", type="primary"):
                try:
                    auth.delete_account(user.id, password)
                    sign_out()
                    st.switch_page(LOGIN_PAGE)
                except auth.AuthError as exc:
                    st.error(str(exc))


frame()
me = require_user()
page_header("user-check", "ანგარიში", "თქვენი პროფილი და ყველაფერი, რაც თქვენზე ინახება: ნახვა, ჩამოტვირთვა, წაშლა.")
with st.container(key="account_settings"):
    md('<div class="ag-section">შეკვეთების პარამეტრები</div>')
    st.caption("შეკვეთის დასაწყებად მიმართეთ აგენტს. აქ ნახავთ და შეცვლით შენახულ პარამეტრებს.")
    for col, (path, label, icon) in zip(st.columns(len(SETTINGS_PAGES)), SETTINGS_PAGES):
        with col:
            st.page_link(path, label=label, icon=icon, width="stretch")
profile(me)
linked_stores(me.id)
my_data(me)
danger_zone(me)
