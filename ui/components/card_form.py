"""ბარათის ფორმა ჩატის ქვეშ: ნამდვილ მაღაზიაში („ყველაფერი") ბარათით გადახდისთვის (pending kind "card").

მონაცემები მხოლოდ მეხსიერებაში გადადის (Session.card → payment adapter → მაღაზიის ბანკის გვერდი). არც ბაზაში,
არც ჩატის ისტორიაში, არც LLM-თან არ ხვდება; ფორმა გაგზავნისთანავე იწმინდება. ეს სატესტო ბანკია: ნამდვილი
ბარათი არ შეიყვანოთ. სტილი: styles/cards.css (.st-key-card_card).
"""
import re

import streamlit as st

from ui import payment_methods
from ui.components.icons import icon
from ui.format import gel, store
from ui.markup import esc, md
from ui.state import act, require_user

TEST_CARDS = "სატესტო ბარათები: 4111 1111 1111 1111 გადის, 4000 0000 0000 0002 უარყოფილია. ვადა: ნებისმიერი მომავალი."


def _check(number: str, expiry: str, cvc: str) -> str | None:
    """ფორმატი UI-შიც, რომ შეცდომა მაშინვე ჩანდეს. საბოლოოს მაინც მაღაზიის ბანკი ამოწმებს."""
    if not re.fullmatch(r"\d{13,19}", re.sub(r"[\s-]", "", number)):
        return "ბარათის ნომერი არასწორია."
    if not re.fullmatch(r"\d{2}\s*/\s*\d{2}", expiry.strip()):
        return "ვადა შეიყვანეთ ფორმატით MM/YY."
    if not re.fullmatch(r"\d{3,4}", cvc.strip()):
        return "CVC არასწორია."
    return None


def card_form(agent, p: dict) -> None:
    with st.container(key="card_card"):
        md(f'<div class="ag-title">{icon("card")}<span>ბარათით გადახდა: {esc(store(p["merchant_id"]))}</span></div>')
        md(f'<div class="ag-amount">{gel(p.get("amount"))}</div>'
           '<div class="ag-muted">ბარათის მონაცემებს აგენტი ვერ ხედავს და არსად ვინახავთ. გადახდის შემდეგ '
           'ქრება. ფულს მაღაზიის ბანკი ჩამოჭრის.</div>')
        user_id = require_user().id
        linked_cards = payment_methods.for_user(user_id)
        if linked_cards:
            md('<div class="ag-section">აირჩიეთ მიბმული დემო ბარათი</div>')
            for card in linked_cards:
                details, action = st.columns([3, 2], vertical_alignment="center")
                default = " · ნაგულისხმევი" if card.is_default else ""
                details.markdown(
                    f'<div class="ag-payment-choice"><b>{esc(card.label)}</b>'
                    f'<span>დემო · {esc(card.outcome)}{default}</span></div>',
                    unsafe_allow_html=True,
                )
                if action.button("გადახდა ამ ბარათით", key=f"use_demo_card_{card.profile_id}",
                                 type="primary" if card.is_default else "secondary", width="stretch"):
                    try:
                        credentials = payment_methods.checkout_credentials(user_id, card.profile_id)
                    except payment_methods.PaymentMethodError as exc:
                        st.error(str(exc))
                        return
                    act(agent.provide_card, credentials)
                    return
        else:
            st.info("დემო ბარათი ჯერ მიბმული არ არის.")
            if st.button("დემო ბარათის მიბმა", key="link_demo_card_from_checkout",
                         icon=":material/add_card:"):
                st.switch_page("pages/payment_methods.py")
        st.caption("ჰაკათონის დემოა: გამოიყენება მხოლოდ წინასწარ განსაზღვრული სატესტო ბარათები.")
        with st.form("card_entry", border=False, clear_on_submit=True):
            number = st.text_input("ბარათის ნომერი", key="card_number", placeholder="4111 1111 1111 1111")
            c1, c2 = st.columns(2)
            expiry = c1.text_input("ვადა", key="card_expiry", placeholder="MM/YY")
            cvc = c2.text_input("CVC", key="card_cvc", type="password", max_chars=4)
            holder = st.text_input("მფლობელი", key="card_holder")
            st.caption(TEST_CARDS)
            a, b = st.columns(2)
            pay = a.form_submit_button("გადახდა", key="card_pay", type="primary", width="stretch")
            cancel = b.form_submit_button("გაუქმება", key="card_cancel", width="stretch")
        if cancel:
            act(agent.provide_card, None)
        elif pay:
            error = _check(number, expiry, cvc)
            if error:
                st.error(error)
                return
            act(agent.provide_card, {"number": re.sub(r"[\s-]", "", number), "expiry": expiry.strip(),
                                     "cvc": cvc.strip(), "holder": holder.strip()})
