"""საერთო ჩარჩო, რომელსაც ყოველი გვერდი პირველ ხაზზე იძახებს: სტილები, შესვლის შემოწმება, მარცხენა ზოლი.

რატომ გვერდიდან და არა app.py-დან: ასე გვერდი თავისთავად სრულია და AppTest-იც ყოველ გაშვებაზე
ხედავს ზოლს (app.py-ში page.run()-მდე დახატულს მეორე გაშვებიდან აღარ აჩვენებს).

  frame()             შესვლა სავალდებულოა: სტუმარი გადადის „შესვლის" გვერდზე
  frame(public=True)  ყველასთვის ღიაა (შესვლა, უსაფრთხოება, ჩვენ შესახებ); ზოლი მხოლოდ შესულს უჩანს
"""
import streamlit as st

from ui import theme
from ui.components.sidebar import sidebar
from ui.markup import esc, md
from ui.state import current_user, health

LOGIN_PAGE = "pages/login.py"
LANDING_PAGE = "pages/landing.py"


def _cookie() -> None:
    """sign_in/sign_out-ის მომზადებული სკრიპტი ერთხელ: ბრაუზერი cookie-ს იწერს ან შლის."""
    script = st.session_state.pop("cookie_js", None)
    if script:
        with st.container(key="cookie_box"):  # styles/auth.css: უხილავი, რომ გვერდზე ცარიელი ადგილი არ დატოვოს
            st.html(script, unsafe_allow_javascript=True)


def _workspace_bar() -> None:
    """მთავარ გვერდზე დაბრუნება და სერვისების სტატუსი გვერდის ზედა ნაწილში."""
    down = [name for name, ok in health().items() if not ok]
    if down:
        status = (f'<details class="ag-workspace-status down"><summary>'
                  f'<span class="ag-dot down"></span>{len(down)} სერვისი არ პასუხობს</summary><ul>'
                  + "".join(f'<li>{esc(name)}</li>' for name in down) + '</ul></details>')
    else:
        status = '<span class="ag-workspace-status"><span class="ag-dot ok"></span>სერვისები ხელმისაწვდომია</span>'
    with st.container(key="workspace_bar"):
        home, services = st.columns([1, 1], vertical_alignment="center")
        with home:
            if st.session_state.get("in_account_settings"):
                st.page_link("pages/account.py", label="ანგარიშზე დაბრუნება", icon=":material/arrow_back:")
            st.page_link(LANDING_PAGE, label="მთავარ გვერდზე", icon=":material/home:" if st.session_state.get(
                "in_account_settings") else ":material/arrow_back:")
        with services:
            md(status)


def frame(public: bool = False, *, workspace: bool = True) -> None:
    if not public and current_user() is None:
        st.switch_page(LOGIN_PAGE)
    theme.inject()
    _cookie()
    if workspace and current_user() is not None:
        sidebar()
        _workspace_bar()
