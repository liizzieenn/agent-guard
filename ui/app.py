"""Agent Guard — Streamlit UI (პორტი 8501). სტრუქტურის აღწერა: ui/README.md.

გაშვება პროექტის საქაღალდიდან: python -m streamlit run ui/app.py
საჭიროა გაშვებული სერვისები (scripts/run_all.sh) და ANTHROPIC_API_KEY .env-ში.

ეს ფაილი მხოლოდ სესია და ზედა მენიუა. გვერდები: ui/pages/, თითოეული იწყება frame()-ით
(სტილები + მარცხენა ზოლი, ui/components/frame.py).
"""
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui.state import init_state


def main() -> None:
    st.set_page_config(page_title="Agent Guard", page_icon="🛡️", layout="wide")
    init_state()
    page = st.navigation([
        st.Page("pages/agent.py", title="აგენტი", icon=":material/smart_toy:", default=True),
        st.Page("pages/mandates.py", title="ჩემი მანდატები", icon=":material/verified:"),
        st.Page("pages/security.py", title="უსაფრთხოება", icon=":material/shield_lock:"),
        st.Page("pages/about.py", title="ჩვენ შესახებ", icon=":material/groups:"),
    ], position="top")
    page.run()


if __name__ == "__main__":
    main()
