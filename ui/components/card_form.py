"""ბარათის ფორმა ჩატის ქვეშ: ნამდვილ მაღაზიაში („ყველაფერი") ბარათით გადახდისთვის (pending kind "card").

მონაცემები მხოლოდ მეხსიერებაში გადადის (Session.card → payment adapter → მაღაზიის ბანკის გვერდი). არც ბაზაში,
არც ჩატის ისტორიაში, არც LLM-თან არ ხვდება; ფორმა გაგზავნისთანავე იწმინდება. ეს სატესტო ბანკია: ნამდვილი
ბარათი არ შეიყვანოთ. სტილი: styles/cards.css (.st-key-card_card).
"""
import os
import re

import streamlit as st

from ui import payment_methods
from ui.components.icons import icon
from ui.format import gel, store
from ui.markup import esc, md
from ui.state import act, require_user

TEST_CARDS = "სატესტო ბარათები: 4444 5555 1111 6666 გადის, 4000 0000 0000 0002 უარყოფილია. ვადა: ნებისმიერი მომავალი."


def _check(number: str, expiry: str, cvc: str) -> str | None:
    """ფორმატი UI-შიც, რომ შეცდომა მაშინვე ჩანდეს. საბოლოოს მაინც მაღაზიის ბანკი ამოწმებს."""
    if not re.fullmatch(r"\d{13,19}", re.sub(r"[\s-]", "", number)):
        return "ბარათის ნომერი არასწორია."
    if not re.fullmatch(r"\d{2}\s*/\s*\d{2}", expiry.strip()):
        return "ვადა შეიყვანეთ ფორმატით MM/YY."
    if not re.fullmatch(r"\d{3,4}", cvc.strip()):
        return "CVC არასწორია."
    return None


def _save_sandbox_card(user_id: str, number: str) -> bool:
    # Match the entire public demo number, never last4 on an arbitrary card.
    profile = {"4444555511116666": "visa_approved", "4000000000000002": "visa_declined"}.get(number)
    if profile is None:
        return False
    payment_methods.link_demo(user_id, profile)
    return True


def card_form(agent, p: dict) -> None:
    amount = gel(p.get("amount"))
    user_id = require_user().id
    with st.container(key="card_card"):
        md('<div class="ag-pay-header">'
           f'<span class="ag-pay-icon">{icon("card")}</span>'
           f'<div class="ag-pay-title"><strong>ბარათით გადახდა</strong><small>{esc(store(p["merchant_id"]))}</small></div>'
           f'<div class="ag-pay-total"><small>ჯამი</small><strong>{esc(amount)}</strong></div></div>')
        if os.getenv("TBC_MODE", "mock") != "mock":
            st.info("ამ გადახდისთვის სატესტო ბარათები ვერ გამოიყენება.")
            if st.button("გაუქმება", key="card_cancel_unavailable", type="tertiary"):
                act(agent.provide_card, None)
            return
        cards = payment_methods.for_user(user_id)
        if cards:
            pick_key = f"card_picker_{p['cart_id']}"
            default = next((card for card in cards if card.is_default), cards[0])
            selected = default
            with st.container(key="pay_compact_actions"):
                if st.session_state.get(pick_key, False):
                    by_id = {card.profile_id: card for card in cards}
                    options = [default.profile_id, *(key for key in by_id if key != default.profile_id), "manual"]
                    profile = st.selectbox("სატესტო ბარათი", options, key=f"{pick_key}_option",
                                           format_func=lambda key: by_id[key].label if key in by_id else "სხვა ბარათის შეყვანა")
                    selected = by_id.get(profile)
                if selected:
                    md('<div class="ag-pay-method">'
                       f'<span>{esc(selected.label)}</span><small>სატესტო ბარათი</small></div>')
                    if st.button(f"გადახდა · {amount}", key=f"use_demo_card_{selected.profile_id}",
                                 type="primary", width="stretch"):
                        try:
                            credentials = payment_methods.checkout_credentials(user_id, selected.profile_id)
                        except payment_methods.PaymentMethodError as exc:
                            st.error(str(exc))
                            return
                        act(agent.provide_card, credentials)
                        return
                with st.container(key="pay_compact_links"):
                    left, right = st.columns(2)
                    expanded = st.session_state.get(pick_key, False)
                    if left.button("არჩევის დახურვა" if expanded else "სხვა ბარათი", key="pay_other",
                                   type="tertiary"):
                        st.session_state[pick_key] = not expanded
                        st.rerun()
                    if right.button("გაუქმება", key="pay_cancel_saved", type="tertiary"):
                        act(agent.provide_card, None)
                        return
            if selected:
                return
        else:
            st.caption("შენახული სატესტო ბარათი არ გაქვთ.")
            if st.button("ბარათის მიბმა", key="link_demo_card_from_checkout", type="tertiary"):
                st.switch_page("pages/payment_methods.py")
        st.caption("გამოიყენეთ მხოლოდ სატესტო ბარათი.")
        with st.form("card_entry", border=False, clear_on_submit=True):
            number = st.text_input("ბარათის ნომერი", key="card_number", placeholder="4444 5555 1111 6666")
            c1, c2 = st.columns(2)
            expiry = c1.text_input("ვადა", key="card_expiry", placeholder="MM/YY")
            cvc = c2.text_input("CVC", key="card_cvc", type="password", max_chars=4)
            holder = st.text_input("მფლობელი", key="card_holder")
            st.caption(TEST_CARDS)
            remember = st.checkbox("დავიმახსოვრო ეს სატესტო ბარათი", key="card_remember_demo")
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
            clean_number = re.sub(r"[\s-]", "", number)
            if remember and not _save_sandbox_card(user_id, clean_number):
                st.error("დამახსოვრება მხოლოდ მითითებულ სატესტო ბარათებზეა შესაძლებელი. გადახდა არ დაწყებულა.")
                return
            act(agent.provide_card, {"number": clean_number, "expiry": expiry.strip(),
                                     "cvc": cvc.strip(), "holder": holder.strip()})
