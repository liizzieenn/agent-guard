"""„დაკავშირებული მაღაზიები" (ანგარიშის გვერდი): მაღაზიის ანგარიშის დაკავშირება და გათიშვა.

პაროლი მხოლოდ ერთხელ გადის მაღაზიაში (ui/store_accounts.py). ფორმა იწმინდება გაგზავნის შემდეგ.
სტილი: styles/auth.css (.st-key-srow_).
"""
import streamlit as st

from common.merchants import merchant_name, site_url
from ui import store_accounts
from ui.format import tbilisi_time
from ui.markup import esc, md, pill


def linked_stores(user_id: str) -> None:
    md('<div class="ag-section">დაკავშირებული მაღაზიები</div>')
    md('<div class="ag-note">ზოგ მაღაზიაში ყიდვას თქვენი ანგარიში სჭირდება. დარეგისტრირდით მაღაზიის საიტზე და აქ '
       'დააკავშირეთ: პაროლს მხოლოდ მაღაზიას ვაწვდით, ჩვენთან ინახება მხოლოდ დაშიფრული შესვლის სესია. '
       'აგენტი (AI) ვერც პაროლს ხედავს, ვერც სესიას.</div>')
    linked = {a.merchant_id: a for a in store_accounts.for_user(user_id)}
    for mid in store_accounts.account_stores():
        site = site_url(mid)
        with st.container(key=f"srow_{mid}"):
            a = linked.get(mid)
            if a:
                text, drop = st.columns([6, 1.4], vertical_alignment="center")
                text.markdown(f'<div class="ag-row"><b>{esc(a.name_ka)}</b><span>{pill("დაკავშირებულია", "ok")}'
                              f'{esc(a.label)} · {esc(tbilisi_time(a.linked_at))}</span></div>',
                              unsafe_allow_html=True)
                if drop.button("გათიშვა", key=f"sunlink_{mid}", icon=":material/link_off:", width="stretch"):
                    store_accounts.unlink(user_id, mid)
                    st.rerun()
                continue
            md(f'<div class="ag-row"><b>{esc(merchant_name(mid))}</b><span>{pill("არ არის დაკავშირებული", "warn")}'
               f'<a href="{esc(site)}" target="_blank">{esc(site)}</a></span></div>')
            with st.form(f"slink_{mid}", border=False, clear_on_submit=True):
                c1, c2 = st.columns(2)
                ident = c1.text_input("მაღაზიის ელფოსტა ან ტელეფონი", key=f"sid_{mid}")
                password = c2.text_input("მაღაზიის პაროლი", type="password", key=f"spw_{mid}")
                if st.form_submit_button("დაკავშირება", key=f"slink_submit_{mid}", type="primary"):
                    try:
                        store_accounts.link(user_id, mid, ident, password)
                        st.rerun()
                    except store_accounts.StoreAccountError as exc:
                        st.error(str(exc))
            st.caption(f"ანგარიში ჯერ არ გაქვთ? დარეგისტრირდით: {site}")
