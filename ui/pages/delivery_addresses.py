"""მიტანის მისამართების დამატება და მართვა შეკვეთამდე."""
import streamlit as st

from ui import addresses
from ui.components.frame import frame
from ui.components.header import page_header
from ui.components.location_pin import location_pin
from ui.format import address
from ui.markup import esc, md
from ui.state import require_user


def _fields(label: str, a: addresses.Address | None = None) -> dict:
    left, right = st.columns(2)
    return {
        "recipient_ka": left.text_input("მიმღების სახელი და გვარი", a.recipient_ka if a else "",
                                        key=f"ar_{label}", max_chars=120, autocomplete="name"),
        "phone": right.text_input("ტელეფონი", a.phone if a else "", key=f"ap_{label}",
                                  max_chars=32, autocomplete="tel"),
        "city": left.text_input("ქალაქი", a.city if a else "", key=f"ac_{label}",
                                max_chars=80, autocomplete="address-level2"),
        "address_ka": right.text_input("ქუჩა, სახლი, ბინა", a.address_ka if a else "", key=f"aa_{label}",
                                       max_chars=220, autocomplete="street-address"),
        "note_ka": st.text_input("შენიშვნა კურიერისთვის (არასავალდებულო)", a.note_ka if a else "",
                                 key=f"an_{label}", max_chars=220),
    }


def _address_row(user_id: str, a: addresses.Address) -> None:
    recipient, location = address(a.ship_to())
    with st.container(key=f"arow_{a.id}"):
        details, actions = st.columns([5, 1.4], vertical_alignment="center")
        details.markdown(f'<div class="ag-row"><b>{esc(recipient)}</b><span>{esc(location)}</span></div>',
                         unsafe_allow_html=True)
        if actions.button("წაშლა", key=f"adel_{a.id}", icon=":material/delete:", width="stretch"):
            addresses.delete(user_id, a.id)
            st.rerun()
        with st.expander("შეცვლა"), st.form(f"aedit_{a.id}", border=False):
            fields = _fields(a.id, a)
            if st.form_submit_button("შენახვა", key=f"asave_{a.id}", type="primary"):
                try:
                    addresses.update(user_id, a.id, fields)
                except addresses.AddressError as exc:
                    st.error(str(exc))
                else:
                    st.rerun()


frame()
me = require_user()
page_header("pin", "ჩემი მისამართები", "წინასწარ შეინახეთ მიტანის მისამართი. შეკვეთის მომზადებისას აგენტი შემოგთავაზებთ.")

if st.session_state.pop("address_added", False):
    st.success("მისამართი შენახულია.")

saved = addresses.for_user(me.id)
with st.expander("მისამართის დამატება", expanded=not saved, icon=":material/add_location_alt:"):
    st.caption("სურვილის შემთხვევაში მიუთითეთ თქვენი ზუსტი წერტილიც. მდებარეობის ჩართვა სავალდებულო არ არის.")
    point = location_pin()
    with st.form("add_delivery_address", border=False, clear_on_submit=False):
        fields = _fields("new")
        if st.form_submit_button("მისამართის შენახვა", key="asave_new", type="primary"):
            try:
                if point:
                    note = " · ".join(filter(None, (fields["note_ka"].strip(), point)))
                    if len(note) > 200:
                        raise addresses.AddressError("რუკის წერტილის დასამატებლად კურიერის შენიშვნა შეამოკლეთ.")
                    fields["note_ka"] = note
                addresses.remember(me.id, fields)
            except addresses.AddressError as exc:
                st.error(str(exc))
            else:
                st.session_state["address_added"] = True
                st.rerun()

md('<div class="ag-section">შენახული მისამართები</div>')
if not saved:
    md('<div class="ag-empty">შენახული მისამართი ჯერ არ გაქვთ.</div>')
else:
    for item in saved:
        _address_row(me.id, item)
    st.caption("აქ შეტანილი ცვლილება უკვე დადასტურებულ შეკვეთაზე არ აისახება.")
