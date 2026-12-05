"""მომხმარებლის პრეფერენციები და Agent Guard-ში შენახული, არააქტიური გამოწერის გეგმები."""
import streamlit as st

from ui import personal_data
from ui.components.frame import frame
from ui.components.header import page_header
from ui.markup import esc, kv, md, money
from ui.state import require_user

KINDS = {"membership": "მაღაზიის წევრობა", "product": "პროდუქტის პერიოდული მიწოდება"}
INTERVALS = {"weekly": "კვირაში ერთხელ", "monthly": "თვეში ერთხელ", "quarterly": "სამ თვეში ერთხელ",
             "yearly": "წელიწადში ერთხელ", "custom": "სხვა პერიოდი"}


frame()
user = require_user()
page_header("calendar", "ჩემი გამოწერის გეგმები", "შენახული არჩევანი და პირადი პრეფერენციები.")

md('<div class="ag-section">შენახული გეგმები</div>')
st.warning("ეს ჩანაწერები მხოლოდ Agent Guard-ში ინახება. მაღაზიაში გამოწერა არ არის გააქტიურებული, "
           "ავტომატური შეკვეთა ან გადახდა არ შესრულდება და წევრის სარგებელი არ მოქმედებს.")
plans = personal_data.subscription_records(user.id)
if not plans:
    md('<div class="ag-empty">შენახული გეგმა ჯერ არ გაქვთ.</div>')
for plan in plans:
    rows = [("ტიპი", KINDS[plan.kind]), ("გეგმა", esc(plan.name_ka))]
    if plan.product_ka:
        rows.append(("პროდუქტი", esc(plan.product_ka)))
    rows.append(("პერიოდი", INTERVALS[plan.interval]))
    if plan.price_minor is not None:
        rows.append(("მითითებული ფასი", money({"amount_minor": plan.price_minor, "currency": "GEL"})))
    if plan.details_ka:
        rows.append(("პირობები", esc(plan.details_ka)))
    with st.container(key=f"plan_{plan.id}"):
        kv(rows)
        if st.button("წაშლა შენახული გეგმებიდან", key=f"remove_plan_{plan.id}",
                     icon=":material/delete:"):
            personal_data.remove_subscription_record(user.id, plan.id)
            st.rerun()

md('<div class="ag-section">AI-ის დამახსოვრებული პრეფერენციები</div>')
saved = personal_data.preferences(user.id)
if not saved:
    md('<div class="ag-empty">პრეფერენცია ჯერ არ დაგიმახსოვრებიათ. უთხარით აგენტს, მაგალითად: '
       '„დაიმახსოვრე ჩემი სტანდარტული ყავა“.</div>')
for preference in saved:
    with st.container(key=f"preference_{preference.topic}"):
        kv([("კატეგორია", esc(preference.topic)), ("არჩევანი", esc(preference.details_ka))])
        if st.button("წაშლა", key=f"forget_preference_{preference.topic}", icon=":material/delete:"):
            personal_data.forget(user.id, preference.topic)
            st.rerun()
