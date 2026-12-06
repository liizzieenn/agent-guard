"""Collect order details without sending them into the chat prompt or making a payment."""
import math

import streamlit as st
from pydantic import ValidationError

from common.merchants import PAYMENT_METHODS_KA
from mandate.models import ShipTo
from ui import addresses
from ui.components.icons import icon
from ui.markup import address_html, md
from ui.state import act, require_user

_NEW = "new"
_SUPPORTED_METHODS = frozenset({"card_prepaid", "solana_devnet", "cash_on_delivery"})


def _address_fields(key: str) -> dict:
    left, right = st.columns(2)
    return {
        "recipient_ka": left.text_input("სახელი და გვარი", key=f"{key}_recipient", max_chars=100,
                                        autocomplete="name"),
        "phone": right.text_input("ტელეფონი", key=f"{key}_phone", max_chars=20, autocomplete="tel",
                                  placeholder="599 12 34 56"),
        "city": left.text_input("ქალაქი", key=f"{key}_city", max_chars=60, autocomplete="address-level2"),
        "address_ka": right.text_input("ქუჩა, სახლი, ბინა", key=f"{key}_street", max_chars=200,
                                        autocomplete="street-address"),
        "note_ka": st.text_input("შენიშვნა კურიერისთვის (არასავალდებულო)", key=f"{key}_note", max_chars=200),
    }


def checkout_details(agent, p: dict) -> None:
    """One local form creates a draft; the existing order confirmation remains a separate action."""
    user = require_user()
    saved = addresses.for_user(user.id)
    by_id = {a.id: a for a in saved}
    form_id = p.get("form_id")
    key = f"checkout_details_{form_id or 'active'}"
    methods = [method for method in dict.fromkeys(p.get("payment_methods") or []) if method in _SUPPORTED_METHODS]
    qty = p.get("quantity")
    budget = p.get("max_total_gel")
    suggested_budget = float(budget) if type(budget) in (int, float) and math.isfinite(budget) and budget >= 0.01 else None

    with st.container(key="card_checkout_details"):
        md(f'<div class="ag-title">{icon("pin")}<span>შეკვეთის დეტალები</span></div>')
        st.text(str(p.get("title") or p.get("sku") or ""))
        pick = _NEW
        if saved:
            last = saved[0]
            st.caption("ბოლოს გამოყენებული მიწოდების მისამართი")
            md(f'<div class="ag-addr">{address_html(last.ship_to())}</div>')

            def label(value: str) -> str:
                if value == _NEW:
                    return "სხვა მისამართის შეყვანა"
                if value == last.id:
                    return "კი, გამოვიყენოთ ეს მისამართი"
                other = by_id[value]
                return f"შენახული: {other.city}, {other.address_ka}"

            pick = st.radio("დაადასტურეთ მიწოდების მისამართი", [*by_id, _NEW], index=None,
                            format_func=label, key=f"{key}_address_pick")

        if not methods:
            st.warning("ამ შეკვეთისთვის გადახდის ხელმისაწვდომი მეთოდი ვერ დადასტურდა.")
        else:
            with st.form(key, border=False, clear_on_submit=False, enter_to_submit=False):
                if pick == _NEW:
                    if saved:
                        st.caption("ახალი მიწოდების მისამართი")
                    fields = _address_fields(key)
                    remember = st.checkbox("დავიმახსოვროთ მისამართი შემდეგი შეკვეთისთვის", value=True,
                                           key=f"{key}_remember")
                else:
                    fields, remember = None, True
                left, right = st.columns([1, 2])
                quantity = left.number_input("რაოდენობა", min_value=1, max_value=20,
                                             value=qty if type(qty) is int and 1 <= qty <= 20 else 1,
                                             step=1, key=f"{key}_quantity")
                total = right.number_input("მაქსიმალური ჯამი (₾), მიტანის ჩათვლით", min_value=0.01,
                                           value=suggested_budget, step=1.0, format="%.2f", key=f"{key}_budget")
                size = st.text_input("ზომა", value=str(p.get("size") or ""), max_chars=50,
                                     key=f"{key}_size").strip() if p.get("requires_size") else None
                color = st.text_input("ფერი", value=str(p.get("color_preference_ka") or ""), max_chars=80,
                                      placeholder="მაგ. შავი, ან ფერს მნიშვნელობა არ აქვს",
                                      key=f"{key}_color").strip() if p.get("requires_color") else None
                method = st.radio("გადახდის მეთოდი", methods, index=methods.index("solana_devnet") if "solana_devnet" in methods else None,
                                  format_func=PAYMENT_METHODS_KA.__getitem__,
                                  key=f"{key}_payment")
                st.caption("ამ ფორმით მხოლოდ შეკვეთის მონახაზი შეიქმნება. შეკვეთას ცალკე დაადასტურებთ.")
                if st.form_submit_button("შეკვეთის მომზადება", type="primary", width="stretch", key=f"{key}_submit"):
                    if pick is None:
                        st.error("აირჩიეთ შენახული მისამართი ან მიუთითეთ ახალი.")
                    elif total is None:
                        st.error("მიუთითეთ მაქსიმალური ჯამი, მიტანის ჩათვლით.")
                    elif size == "" or color == "":
                        st.error("შეავსეთ საჭირო ზომა და ფერი.")
                    elif method is None:
                        st.error("აირჩიეთ გადახდის მეთოდი.")
                    else:
                        try:
                            clean = addresses.clean(fields) if fields is not None else None
                            if clean is not None:
                                ShipTo.model_validate(clean)
                        except addresses.AddressError as exc:
                            st.error(str(exc))
                        except ValidationError:
                            # Validation errors include the entered values; don't echo them in UI or logs.
                            st.error("მისამართი არასრულია ან ტელეფონის ფორმატი არასწორია. გადაამოწმეთ ველები.")
                        else:
                            details = {
                                "form_id": form_id, "address_id": pick if pick in by_id else None,
                                "new_address": clean, "quantity": quantity, "max_total_gel": total,
                                "payment_method": method, "remember": remember,
                            }
                            if size is not None:
                                details["size"] = size
                            if color is not None:
                                details["color_preference_ka"] = color
                            act(agent.submit_checkout_details, details)
        if st.button("ფორმის დახურვა", key=f"{key}_cancel", type="tertiary"):
            act(agent.cancel_checkout_details)
