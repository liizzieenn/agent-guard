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
                membership_row(user_id, mid)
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


def membership_row(user_id: str, mid: str) -> None:
    """⭐ გამოწერა: სტატუსი და ღილაკი. ყოველთვიური გადახდაა, ამიტომ მხოლოდ მომხმარებელი იწყებს (არა აგენტი)."""
    sub = store_accounts.membership(user_id, mid)
    if not sub or not sub.get("enabled"):
        return
    price = f"{sub['price_minor'] / 100:.2f}".replace(".", ",") + " ₾/თვე"
    if sub.get("is_member"):
        until = tbilisi_time(sub["current_period_end"]) if sub.get("current_period_end") else ""
        renew = "განახლდება ავტომატურად" if sub.get("auto_renew") else "არ განახლდება"
        md(f'<div class="ag-note">⭐ გამომწერი ხართ · {esc(until)}-მდე · {renew} · '
           f'დაზოგეთ {sub.get("saved_minor", 0) / 100:g} ₾</div>')
        if sub.get("can_cancel") and st.button("გამოწერის გაუქმება", key=f"subcancel_{mid}"):
            try:
                store_accounts.cancel_membership(user_id, mid)
                st.rerun()
            except store_accounts.StoreAccountError as exc:
                st.error(str(exc))
        return
    url_key = f"suburl_{mid}"
    if st.session_state.get(url_key):
        st.link_button("💳 გადახდა მაღაზიის ბანკის გვერდზე", st.session_state[url_key], type="primary")
        st.caption("ბარათს მაღაზიის ბანკის გვერდზე შეიყვანთ. გადახდის შემდეგ აქ დაბრუნდით და განაახლეთ გვერდი.")
        if st.button("სტატუსის განახლება", key=f"subrefresh_{mid}"):
            st.session_state.pop(url_key, None)
            st.rerun()
        return
    md(f'<div class="ag-note">⭐ გამოწერა {esc(price)}: უფასო მიტანა და ფასდაკლებები მხოლოდ გამომწერებისთვის. '
       'ყოველთვიური გადახდაა, ამიტომ აგენტი მას ვერ გააფორმებს: იწყებთ მხოლოდ თქვენ.</div>')
    if sub.get("can_subscribe") and st.button(f"⭐ გამოწერა ({price})", key=f"subscribe_{mid}"):
        try:
            st.session_state[url_key] = store_accounts.start_membership(user_id, mid)
            st.rerun()
        except store_accounts.StoreAccountError as exc:
            st.error(str(exc))
