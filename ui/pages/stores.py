"""გვერდი „მაღაზიები": სანდო მაღაზიების სია (ჩართვა/გამორთვა) და ახალი მაღაზიის დამატება (ui/stores.py).

აგენტი მხოლოდ სანდო და აქტიურ (ინტეგრირებულ) მაღაზიებში ყიდულობს. მომხმარებლის დამატებული უცნობი საიტი
ინტეგრაციამდე „მოლოდინშია". სტილი: styles/stores.css.
"""
import streamlit as st

from agent import service_shops
from agent.service_catalogs import sources
from common.merchants import MERCHANTS, checkout_allowed, jury_mode
from ui import stores
from ui.components.frame import frame
from ui.components.header import page_header
from ui.markup import esc, md, pill
from ui.state import require_user

FLASH = "stores_flash"


def _toggle(user_id: str, store_id: str) -> None:
    stores.set_trusted(user_id, store_id, bool(st.session_state[f"trust_{store_id}"]))


def store_row(user_id: str, s: stores.Store) -> None:
    status = (pill("მხოლოდ შედარება", "info") if jury_mode() and not checkout_allowed(s.id)
              else pill("შეკვეთისთვის", "ok") if jury_mode()
              else pill("აგენტი ყიდულობს", "ok") if s.status == "active" and s.trusted
              else pill("ინტეგრაცია მოლოდინში", "warn") if s.status == "pending"
              else pill("არ არის სანდო", "info"))
    origin = "თქვენ დაამატეთ" if s.mine else "ინტეგრირებული მაღაზია"
    with st.container(key=f"srow_{s.id}"):
        text, trust, drop = st.columns([5, 1.6, 1.3], vertical_alignment="center")
        text.markdown(f'<div class="ag-store"><b>{esc(s.name_ka)}</b><span><code>{esc(s.website)}</code>'
                      f'{status}<em>{origin}</em></span></div>', unsafe_allow_html=True)
        if not jury_mode():
            trust.toggle("სანდოა", value=s.trusted, key=f"trust_{s.id}", on_change=_toggle, args=(user_id, s.id))
        if stores.can_remove_from_list(s.id):
            if drop.button("წაშლა", key=f"drop_{s.id}", icon=":material/delete:", width="stretch",
                           help="ამოიღე შენი სიიდან. ნებისმიერ დროს შეგიძლია აღდგენა."):
                if stores.remove_from_list(user_id, s.id):
                    st.session_state[FLASH] = f"„{s.name_ka}“ შენი სიიდან ამოღებულია."
                st.rerun()
        elif jury_mode():
            drop.caption("ძირითადი მაღაზია")


def add_form(user_id: str) -> None:
    md('<div class="ag-section">მაღაზიის დამატება</div>')
    with st.form("add_store", border=False):
        name, site = st.columns(2)
        name_ka = name.text_input("სახელი", key="store_name", placeholder="მაგ. ბავშვის მაღაზია")
        website = site.text_input("საიტი", key="store_site", placeholder="მაგ. shop.ge")
        if st.form_submit_button("დამატება", key="store_add", icon=":material/add:", type="primary"):
            try:
                s = stores.add(user_id, name_ka, website)
            except stores.StoreError as exc:
                st.error(str(exc))
                return
            st.session_state[FLASH] = (
                f"„{s.name_ka}“ ჩვენთან უკვე ინტეგრირებულია და სანდოებში დაემატა: აგენტი მასშიც მოძებნის."
                if s.status == "active" else
                f"„{s.name_ka}“ დაემატა. ინტეგრაციამდე აგენტი იქ ვერ იყიდის: მაღაზიასთან კავშირი ჯერ არ გვაქვს.")
            st.rerun()


frame()
me = require_user()
page_header("store", "მაღაზიები",
            "აქ შეგიძლია მართო მაღაზიები, რომლებსაც ძიებისას ვამოწმებთ." if jury_mode()
            else "აგენტი ყიდულობს მხოლოდ თქვენს სანდო მაღაზიებში. სხვა მაღაზიას თუ იპოვის, ჯერ გკითხავთ.")
if flash := st.session_state.pop(FLASH, None):
    st.success(flash)
md('<div class="ag-note">სანდო მაღაზიები ხელმოწერილ მიზანში იწერება. Firewall გადახდას დაბლოკავს, თუ კალათა '
   'სხვა მაღაზიიდანაა. ცვლილება შემდეგ მიზანზე მოქმედებს, უკვე დადასტურებულს არ ცვლის.</div>')
visible = [row for row in stores.for_user(me.id) if not jury_mode() or row.id in MERCHANTS]
if not visible:
    st.caption("სიაში მაღაზიები აღარ არის. შეგიძლია ამოღებული მაღაზიის აღდგენა.")
for row in visible:
    store_row(me.id, row)
removed = [row for row in stores.for_user(me.id, removed=True) if not jury_mode() or row.id in MERCHANTS]
if removed:
    with st.expander(f"სიიდან ამოღებული ({len(removed)})"):
        for row in removed:
            info, action = st.columns([5, 2], vertical_alignment="center")
            info.write(row.name_ka)
            if action.button("აღდგენა", key=f"restore_{row.id}", icon=":material/undo:", width="stretch"):
                stores.restore_to_list(me.id, row.id)
                st.session_state[FLASH] = f"„{row.name_ka}“ სიაში დაბრუნდა."
                st.rerun()
if not jury_mode():
    add_form(me.id)


if catalog_sources := sources():
    md('<div class="ag-section">საჭმელი, ყავა და კრიპტო</div>')
    for _kind, (name, url) in catalog_sources.items():
        label, link = st.columns([3, 1], vertical_alignment="center")
        label.markdown(f"**{name}** · აგენტთან ჩატში ეძებს, შეკვეთა თქვენი დასტურით")
        link.link_button("საიტის გახსნა", service_shops.public_url("chqara" if _kind == "delivery" else _kind),
                         width="stretch")
