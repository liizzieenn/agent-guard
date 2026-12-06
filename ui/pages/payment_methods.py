"""გვერდი „გადახდის მეთოდები": მხოლოდ დემო ბარათების მიბმა/არჩევა."""
import streamlit as st

from common.merchants import personal_devnet_wallet_required, ready_demo_payer
from ui import devnet_wallets, payment_methods
from ui.components.frame import frame
from ui.components.header import page_header
from ui.markup import esc, md, pill
from ui.state import require_user


def _linked_card(user_id: str, card: payment_methods.DemoCard) -> None:
    with st.container(key=f"pm_linked_{card.profile_id}"):
        details, action = st.columns([4, 2], vertical_alignment="center")
        status = pill("ნაგულისხმევი", "ok") if card.is_default else pill("მიბმული · დემო", "info")
        details.markdown(
            f'<div class="ag-payment-card"><div class="ag-payment-brand">{esc(card.brand)}</div>'
            f'<div class="ag-payment-number">•••• {esc(card.last4)}</div>'
            f'<div class="ag-payment-meta">{status}<span>{esc(card.outcome)}</span></div></div>',
            unsafe_allow_html=True,
        )
        if not card.is_default and action.button(
            "ნაგულისხმევად არჩევა", key=f"pm_default_{card.profile_id}", width="stretch"
        ):
            payment_methods.set_default(user_id, card.profile_id)
            st.rerun()
        if action.button("მიბმის მოხსნა", key=f"pm_unlink_{card.profile_id}", width="stretch"):
            payment_methods.unlink(user_id, card.profile_id)
            st.rerun()


def _available_card(user_id: str, card: payment_methods.DemoCard, linked: set[str]) -> None:
    with st.container(key=f"pm_available_{card.profile_id}"):
        details, action = st.columns([4, 2], vertical_alignment="center")
        details.markdown(
            f'<div class="ag-payment-card available"><div class="ag-payment-brand">{esc(card.brand)}</div>'
            f'<div class="ag-payment-number">•••• {esc(card.last4)}</div>'
            f'<div class="ag-payment-meta"><span>{esc(card.outcome)}</span></div></div>',
            unsafe_allow_html=True,
        )
        if card.profile_id in linked:
            action.button("უკვე მიბმულია", key=f"pm_linked_disabled_{card.profile_id}",
                          width="stretch", disabled=True)
        elif action.button("დემო ბარათის მიბმა", key=f"pm_link_{card.profile_id}",
                           width="stretch", type="primary"):
            payment_methods.link_demo(user_id, card.profile_id)
            st.rerun()


frame()
me = require_user()
page_header("card", "გადახდის მეთოდები",
            "იხილეთ მიბმული სატესტო ბარათები და აირჩიეთ, რომლითაც დემო შეკვეთას გადაიხდით.")

md('<div class="ag-payment-demo-note"><b>დემო რეჟიმი</b><span>ეს ბარათები mock ბანკის სატესტო პროფილებია. '
   'ნამდვილი ბარათის მონაცემები აქ არ შეიყვანება და არ ინახება.</span></div>')

if personal_devnet_wallet_required():
    with st.container(border=True):
        md('<div class="ag-section">Solana Devnet საფულე</div>')
        if ready_demo_payer() and not devnet_wallets.address_for_user(me.id):
            st.success("ჰაკათონის დემოს საფულე მზადაა. საკუთარი მისამართის მიბმა სავალდებულო არ არის.")
        st.markdown(
            "**ტესტისთვის გამოიყენე შენი Solana Devnet მისამართი.** მაგალითად, Phantom-ში გახსენი "
            "Settings → Developer Settings → Testnet Mode და აირჩიე **Solana Devnet** "
            "(არა Solana Testnet). შემდეგ დააკოპირე შენი **Receive** მისამართი და ჩასვი ქვემოთ."
        )
        st.caption("იმავე მისამართზე დაგჭირდება საცდელი SOL თანხისა და საკომისიოსთვის. პაროლი ან აღდგენის ფრაზა არ შეიყვანო.")
        st.markdown("[Phantom-ის ინსტრუქცია](https://help.phantom.com/articles/5997313271699) · "
                    "[საცდელი SOL-ის მიღება](https://faucet.solana.com/)")

        if linked_wallet := devnet_wallets.address_for_user(me.id):
            st.code(linked_wallet)
            if st.button("საფულის მიბმის მოხსნა", key="unlink_devnet_wallet", type="tertiary"):
                devnet_wallets.unlink(me.id)
                st.rerun()
        else:
            with st.form("devnet_wallet_link", clear_on_submit=True, border=False):
                addr = st.text_input("Solana-ს საჯარო მისამართი", max_chars=44, autocomplete="off")
                if st.form_submit_button("Devnet საფულის მიბმა"):
                    try:
                        devnet_wallets.link(me.id, addr)
                    except ValueError as exc:
                        st.error(str(exc))
                    else:
                        st.rerun()

linked_cards = payment_methods.for_user(me.id)
md('<div class="ag-section">მიბმული ბარათები</div>')
if linked_cards:
    for card in linked_cards:
        _linked_card(me.id, card)
else:
    md('<div class="ag-empty">ბარათი ჯერ მიბმული არ არის. ქვემოთ აირჩიეთ დემო ბარათი.</div>')

md('<div class="ag-section">დემო ბარათების არჩევანი</div>')
linked_ids = {card.profile_id for card in linked_cards}
for card in payment_methods.demo_catalog():
    _available_card(me.id, card, linked_ids)

st.caption("გადახდისას გამოჩნდება არჩეული ბარათი. ეს მხოლოდ ჰაკათონის mock დემოა და რეალურ თანხას არ ჩამოჭრის.")
