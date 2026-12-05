"""Agent Guard — Streamlit UI (პორტი 8501). სტრუქტურის აღწერა: ui/README.md.

გაშვება პროექტის საქაღალდიდან: python -m streamlit run ui/app.py
საჭიროა გაშვებული სერვისები (scripts/run_all.sh) და ANTHROPIC_API_KEY .env-ში.

ეს ფაილი მხოლოდ სესია და ზედა მენიუა. გვერდები: ui/pages/, თითოეული იწყება frame()-ით
(სტილები + შესვლის შემოწმება + მარცხენა ზოლი, ui/components/frame.py).

ყველა გვერდი ყოველთვის რეგისტრირებულია, მენიუში კი მხოლოდ ის ჩანს, რაც ახლა გამოსადეგია:
სტუმარს „შესვლა", შესულს „აგენტი", „ჩემი მანდატები", „მაღაზიები", „ანგარიში". ასე შესვლა/გასვლისას გვერდის
გადართვა (st.switch_page) ყოველთვის მუშაობს და „გვერდი ვერ მოიძებნა" არ ჩნდება.
"""
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui.state import current_user, init_state


def main() -> None:
    st.set_page_config(page_title="Agent Guard", page_icon="🛡️", layout="wide")
    init_state()
    member = "visible" if current_user() else "hidden"
    guest = "hidden" if current_user() else "visible"
    page = st.navigation([
        st.Page("pages/agent.py", title="აგენტი", icon=":material/smart_toy:", default=True, visibility=member),
        st.Page("pages/mandates.py", title="ჩემი მანდატები", icon=":material/verified:", visibility=member),
        st.Page("pages/stores.py", title="მაღაზიები", icon=":material/storefront:", visibility=member),
        st.Page("pages/security.py", title="უსაფრთხოება", icon=":material/shield_lock:"),
        st.Page("pages/about.py", title="ჩვენ შესახებ", icon=":material/groups:"),
        st.Page("pages/account.py", title="ანგარიში", icon=":material/account_circle:", visibility=member),
        st.Page("pages/login.py", title="შესვლა", icon=":material/login:", visibility=guest),
    ], position="top")
    page.run()


if __name__ == "__main__":
    main()
