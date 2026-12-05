"""გვერდი „შესვლა": შესვლა და რეგისტრაცია (ui/auth.py). შესულს ეს გვერდი აგენტთან გადაჰყავს.

წარმატებისას sign_in() ბაზაში სესიას ქმნის, token-ს კი ბრაუზერის cookie-ში წერს (frame() → st.html),
ამიტომ გადატვირთვის შემდეგაც შესული რჩება. სტილი: styles/auth.css.
"""
import streamlit as st

from ui import auth
from ui.components.frame import frame
from ui.components.icons import icon
from ui.markup import md
from ui.state import current_user, sign_in

AGENT_PAGE = "pages/agent.py"
PROMISES = [("lock", "ბიუჯეტს ვერ გადააჭარბებს"), ("shield-check", "გადახდამდე Firewall ამოწმებს"),
            ("badge-check", "ყოველი ყიდვა ხელმოწერილი მანდატით")]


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

intro, box = st.columns([1.1, 1], gap="large")
with intro:
    md('<div class="ag-login-intro"><div class="ag-login-brand">' + icon("shield") + '<span>Agent Guard</span></div>'
       '<h1>უსაფრთხო ყიდვა AI აგენტით</h1>'
       '<p>აგენტი თქვენ მაგივრად პოულობს და ყიდულობს, მაგრამ მხოლოდ იმ ფარგლებში, რასაც თქვენ დაადასტურებთ.</p>'
       '<ul>' + "".join(f"<li>{icon(name)}<span>{text}</span></li>" for name, text in PROMISES) + "</ul></div>")
with box, st.container(key="auth_card"):
    login_tab, register_tab = st.tabs(["შესვლა", "რეგისტრაცია"])
    with login_tab:
        _login_form()
    with register_tab:
        _register_form()
    st.caption("შესვლის შემდეგ საუბრები და მანდატები თქვენს ანგარიშზე ინახება. ნახვა და წაშლა: „ანგარიში“.")
