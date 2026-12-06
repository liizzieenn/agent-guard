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
from ui.state import current_user, health, init_state

LOGIN_PAGE = "pages/login.py"


def _cookie() -> None:
    """Keep login cookie delivery available through Streamlit page reruns."""
    script = (st.session_state.get("cookie_js") if current_user() is not None
              else st.session_state.pop("cookie_js", None))
    if script:
        with st.container(key="cookie_box"):  # styles/auth.css: უხილავი, რომ გვერდზე ცარიელი ადგილი არ დატოვოს
            st.html(script, unsafe_allow_javascript=True)


def _workspace_bar() -> None:
    """სერვისების სტატუსი და ანგარიშის ქვეპუნქტიდან დაბრუნება."""
    down = [name for name, ok in health().items() if not ok]
    if down:
        status = (f'<details class="ag-workspace-status down"><summary>'
                  f'<span class="ag-dot down"></span>{len(down)} სერვისი არ პასუხობს</summary><ul>'
                  + "".join(f'<li>{esc(name)}</li>' for name in down) + '</ul></details>')
    else:
        status = '<span class="ag-workspace-status"><span class="ag-dot ok"></span>სერვისები ხელმისაწვდომია</span>'
    with st.container(key="workspace_bar"):
        if st.session_state.get("in_account_settings"):
            back, services = st.columns([1, 1], vertical_alignment="center")
            with back:
                st.page_link("pages/account.py", label="ანგარიშზე დაბრუნება", icon=":material/arrow_back:")
            with services:
                md(status)
        else:
            md(status)


def frame(public: bool = False, *, workspace: bool = True) -> None:
    # Streamlit can enter a page directly; initialize before reading its auth/chat state.
    init_state()
    if not public and current_user() is None:
        st.switch_page(LOGIN_PAGE)
    theme.inject()
    _cookie()
    if workspace and current_user() is not None:
        sidebar()
        _workspace_bar()
