"""„დაკავშირებული მაღაზიები" (ანგარიშის გვერდი): მაღაზიის ანგარიშის დაკავშირება და გათიშვა.

პაროლი მხოლოდ ერთხელ გადის მაღაზიაში (ui/store_accounts.py). ფორმა იწმინდება გაგზავნის შემდეგ.
სტილი: styles/auth.css (.st-key-srow_).
"""
import streamlit as st

from common.merchants import merchant_name
from ui import store_accounts
from ui.format import tbilisi_time
from ui.markup import esc, md, pill


def connection_card(agent, pending: dict) -> None:
    """No password fields here: storefront sign-in happens on the storefront."""
    from ui.state import act, require_user

    mid = pending["merchant_id"]
    with st.container(key="card_store_connection"):
        md(f'<div class="ag-row"><b>{esc(pending["title"])}</b><span>{esc(merchant_name(mid))}</span></div>')
        st.caption("შეკვეთის გასაგრძელებლად შედით მაღაზიის საიტზე და შემდეგ დააკავშირეთ ანგარიში.")
        st.link_button("მაღაზიის საიტზე შესვლა", store_accounts.merchant_login_url(mid),
                       icon=":material/open_in_new:")
        st.markdown("[მაღაზიაში უკვე შევედი, განვაახლოთ](/agent)")
        done, cancel = st.columns(2)
        if done.button("ანგარიშის დაკავშირება", key="store_connect_current", type="primary"):
            try:
                # Cloudflare-ზე Worker კონტეინერს შიდა Host-ით (container) მიმართავს; საჯაროს X-Forwarded-Host-ში წერს
                h = st.context.headers
                host = h.get("X-Forwarded-Host") if store_accounts.behind_public_proxy() else None
                store_accounts.connect_browser_session(require_user().id, mid, host or h.get("Host", ""),
                                                       st.context.cookies.get(store_accounts.SESSION_COOKIE))
            except store_accounts.StoreAccountError as exc:
                st.error(str(exc))
            else:
                act(agent.finish_store_connection, True)
        if cancel.button("ახლა არა", key="store_connect_cancel"):
            act(agent.finish_store_connection, False)


def linked_stores(user_id: str) -> None:
    linked = store_accounts.for_user(user_id)
    if not linked:
        return
    md('<div class="ag-section">დაკავშირებული მაღაზიები</div>')
    for account in linked:
        with st.container(key=f"srow_{account.merchant_id}"):
            text, drop = st.columns([6, 1.4], vertical_alignment="center")
            text.markdown(f'<div class="ag-row"><b>{esc(account.name_ka)}</b><span>{pill("დაკავშირებულია", "ok")}'
                          f'{esc(account.label)} · {esc(tbilisi_time(account.linked_at))}</span></div>',
                          unsafe_allow_html=True)
            if drop.button("გათიშვა", key=f"sunlink_{account.merchant_id}", icon=":material/link_off:", width="stretch"):
                store_accounts.unlink(user_id, account.merchant_id)
                st.rerun()
