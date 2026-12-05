"""საერთო ჩარჩო, რომელსაც ყოველი გვერდი პირველ ხაზზე იძახებს: სტილები, შესვლის შემოწმება, მარცხენა ზოლი.

რატომ გვერდიდან და არა app.py-დან: ასე გვერდი თავისთავად სრულია და AppTest-იც ყოველ გაშვებაზე
ხედავს ზოლს (app.py-ში page.run()-მდე დახატულს მეორე გაშვებიდან აღარ აჩვენებს).

  frame()             შესვლა სავალდებულოა: სტუმარი გადადის „შესვლის" გვერდზე
  frame(public=True)  ყველასთვის ღიაა (შესვლა, უსაფრთხოება, ჩვენ შესახებ); ზოლი მხოლოდ შესულს უჩანს
"""
import streamlit as st

from ui import theme
from ui.components.sidebar import sidebar
from ui.state import current_user

LOGIN_PAGE = "pages/login.py"


def _cookie() -> None:
    """sign_in/sign_out-ის მომზადებული სკრიპტი ერთხელ: ბრაუზერი cookie-ს იწერს ან შლის."""
    script = st.session_state.pop("cookie_js", None)
    if script:
        with st.container(key="cookie_box"):  # styles/auth.css: უხილავი, რომ გვერდზე ცარიელი ადგილი არ დატოვოს
            st.html(script, unsafe_allow_javascript=True)


def frame(public: bool = False) -> None:
    if not public and current_user() is None:
        st.switch_page(LOGIN_PAGE)
    theme.inject()
    _cookie()
    if current_user() is not None:
        sidebar()
