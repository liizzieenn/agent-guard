"""მისამართი ჩატის ქვეშ: შენახული მისამართის არჩევა (აგენტის offer_saved_address) და მიზნის მისამართის
შეცვლა გადახდამდე (მიზნის, ბარათის ან გადახდის დასტურის მოლოდინშიც). მისამართს მხოლოდ ამ ღილაკებით ირჩევთ ან ცვლით, LLM-ს ამის საშუალება არ აქვს.
სტილი: styles/cards.css (.st-key-card_address, .ag-addr).
"""
import streamlit as st

from agent.loop import CHANGE_ADDRESS_DURING, Session
from ui import addresses
from ui.components.icons import icon
from ui.format import address
from ui.markup import address_html, esc, md
from ui.state import act, paid, require_user

NEW = "ახალი მისამართი"


def label(a: dict) -> str:
    who, where = address(a)
    return f"{who} · {where}"


def address_card(agent, p: dict) -> None:
    """აგენტი სთავაზობს შენახულ მისამართს: ერთი ან რამდენიმე (ბოლოს გამოყენებული პირველია)."""
    options = p["options"]
    with st.container(key="card_address"):
        md(f'<div class="ag-title">{icon("pin")}<span>გამოვიყენო წინა მისამართი?</span></div>')
        if len(options) == 1:
            md(f'<div class="ag-addr">{address_html(options[0])}</div>')
            picked = options[0]["address_id"]
        else:
            picked = st.radio("შენახული მისამართები", [a["address_id"] for a in options], key="addr_pick",
                              format_func=lambda i: label(next(a for a in options if a["address_id"] == i)),
                              label_visibility="collapsed")
        st.caption("მისამართი ზუსტად ასე ჩაიწერება მიზანში. შეცვლა „ანგარიშის“ გვერდზეც შეგიძლიათ.")
        a, b, _ = st.columns([1.9, 1.7, 1.4])
        if a.button("კი, ამ მისამართზე", type="primary", key="addr_yes", width="stretch"):
            act(agent.choose_address, picked)
        if b.button("სხვა მისამართი", key="addr_no", width="stretch"):
            act(agent.choose_address, None)


def can_change(s: Session) -> bool:
    """მიზანი უკვე შედგა და ჯერ გადახდილი არ არის (მიზნის, ბარათის ან გადახდის დასტურის მოლოდინშიც)."""
    waiting_ok = not s.pending or s.pending["kind"] in CHANGE_ADDRESS_DURING
    return s.intent_status in {"pending_user", "awaiting_funds", "active"} and not paid(s) and waiting_ok


def change_panel(agent, s: Session) -> None:
    """„მისამართის შეცვლა": შენახულიდან არჩევა ან ახალი. ძველი მიზანი უქმდება, ახალს ისევ ადასტურებთ."""
    user = require_user()
    saved = addresses.for_user(user.id)
    current = (s.intent or {}).get("ship_to") or {}
    with st.expander("მისამართის შეცვლა", icon=":material/edit_location_alt:"), \
            st.form("change_address", border=False):
        md(f'<div class="ag-addr-now">ახლა: {esc(label(current))}</div>')
        choices = [a.id for a in saved if label(a.ship_to()) != label(current)] + [NEW]
        by_id = {a.id: a for a in saved}
        pick = st.radio("ახალი მისამართი", choices, key="change_pick",
                        format_func=lambda i: NEW if i == NEW else label(by_id[i].ship_to()))
        c1, c2 = st.columns(2)
        recipient = c1.text_input("მიმღები", key="change_recipient")
        phone = c2.text_input("ტელეფონი", key="change_phone")
        city = c1.text_input("ქალაქი", key="change_city")
        street = c2.text_input("მისამართი", key="change_street", placeholder="ქუჩა, სახლი, ბინა")
        st.caption("ძველი მიზანი გაუქმდება და ბარათზე დაბლოკილი თანხა გათავისუფლდება. ახალ მიზანს ისევ დაადასტურებთ.")
        if st.form_submit_button("შეცვლა", key="change_submit", type="primary"):
            try:
                ship_to = (by_id[pick].ship_to() if pick != NEW else
                           addresses.clean({"recipient_ka": recipient, "phone": phone, "city": city,
                                            "address_ka": street}))
            except addresses.AddressError as exc:
                st.error(str(exc))
                return
            act(agent.change_address, {k: v for k, v in ship_to.items() if v})
