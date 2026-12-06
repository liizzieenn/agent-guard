"""ცალკე გვერდი შესვლისა და რეგისტრაციისთვის (ui/auth.py)."""

import streamlit as st

from ui import auth
from ui.components.frame import frame
from ui.components.header import home_link
from ui.components.icons import icon
from ui.markup import md
from ui.state import current_user, sign_in

AGENT_PAGE = "pages/agent.py"


def _enter(user: auth.User) -> None:
    sign_in(user)
    st.switch_page(AGENT_PAGE)


def _login_form() -> None:
    with st.form("login_form", border=False):
        email = st.text_input("ელფოსტა", key="login_email", autocomplete="email")
        password = st.text_input("პაროლი", type="password", key="login_password", autocomplete="current-password")
        if st.form_submit_button("შესვლა", key="login_submit", type="primary", width="stretch"):
            try:
                _enter(auth.login(email, password))
            except auth.AuthError as exc:
                st.error(str(exc))


def _register_form() -> None:
    with st.form("register_form", border=False):
        name = st.text_input("სახელი", key="reg_name", autocomplete="name")
        email = st.text_input("ელფოსტა", key="reg_email", autocomplete="email")
        password = st.text_input(f"პაროლი (მინიმუმ {auth.MIN_PASSWORD} სიმბოლო)", type="password",
                                 key="reg_password", autocomplete="new-password")
        again = st.text_input("გაიმეორეთ პაროლი", type="password", key="reg_again", autocomplete="new-password")
        if st.form_submit_button("ანგარიშის შექმნა", key="reg_submit", type="primary", width="stretch"):
            try:
                if password != again:
                    raise auth.AuthError("პაროლები ერთმანეთს არ ემთხვევა.")
                _enter(auth.register(name, email, password))
            except auth.AuthError as exc:
                st.error(str(exc))


frame(public=True)
if current_user() is not None:
    st.switch_page(AGENT_PAGE)

with st.container(key="auth_page"):
    home_link()
    md(f'<div class="ag-auth-head"><span class="ag-tag"><span class="chip">{icon("shield-check")}</span>'
       'Agent Guard ანგარიში</span><h1>შესვლა ან რეგისტრაცია</h1>'
       '<p>გააგრძელე უსაფრთხო ყიდვა შენი წესებით.</p></div>')
with st.container(key="auth_card"):
    login_tab, register_tab = st.tabs(["შესვლა", "რეგისტრაცია"])
    with login_tab:
        _login_form()
    with register_tab:
        _register_form()
    st.caption("შესვლის შემდეგ საუბრები და მანდატები თქვენს ანგარიშზე ინახება. ნახვა და წაშლა: „ანგარიში“.")
