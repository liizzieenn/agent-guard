"""Agent Guard — Streamlit UI (პორტი 8501). სტრუქტურის აღწერა: ui/README.md.

გაშვება პროექტის საქაღალდიდან: python -m streamlit run ui/app.py
საჭიროა გაშვებული სერვისები (scripts/run_all.sh) და ANTHROPIC_API_KEY .env-ში.

ეს ფაილი მხოლოდ სესია და ზედა მენიუა. გვერდები: ui/pages/, თითოეული იწყება frame()-ით
(სტილები + შესვლის შემოწმება + მარცხენა ზოლი, ui/components/frame.py).

ყველა გვერდი ყოველთვის რეგისტრირებულია. სტუმრის საწყისი გვერდია landing, შესვლა ცალკე გვერდზეა;
შესულს აპის გვერდები ზედა მენიუში ეჩვენება. ასე შესვლა/გასვლისას გვერდის გადართვა
(st.switch_page) ყოველთვის მუშაობს და „გვერდი ვერ მოიძებნა" არ ჩნდება.
"""
import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui.account_navigation import SETTINGS_PAGES
from ui.state import current_user, init_state


def main() -> None:
    brand_mark = Path(__file__).with_name("static") / "img" / "agent-guard-mark.svg"
    st.set_page_config(page_title="Agent Guard", page_icon=brand_mark, layout="wide")
    init_state()
    signed_in = current_user() is not None
    member = "visible" if signed_in else "hidden"
    guest = "hidden" if signed_in else "visible"
    page = st.navigation([
        st.Page("pages/landing.py", title="მთავარი", default=True, visibility=guest),
        st.Page("pages/agent.py", title="აგენტი", icon=":material/smart_toy:",
                visibility=member),
        st.Page("pages/mandates.py", title="ჩემი მანდატები", icon=":material/verified:", visibility=member),
        *(st.Page(path, title=label, icon=icon, visibility="hidden")
          for path, label, icon in SETTINGS_PAGES),
        st.Page("pages/security.py", title="უსაფრთხოება", icon=":material/shield_lock:", visibility=guest),
        st.Page("pages/about.py", title="ჩვენ შესახებ", icon=":material/groups:", visibility=guest),
        st.Page("pages/developers.py", title="დეველოპერებისთვის", icon=":material/code:", visibility="hidden"),
        st.Page("pages/account.py", title="ანგარიში", icon=":material/account_circle:", visibility=member),
        st.Page("pages/login.py", title="შესვლა", icon=":material/login:",
                visibility=guest),
    ], position="top" if signed_in else "hidden")
    st.session_state["in_account_settings"] = page.url_path in {Path(path).stem for path, _, _ in SETTINGS_PAGES}
    page.run()


if __name__ == "__main__":
    main()
