"""გვერდი „ჩემი მანდატები": ყველა დადასტურებული მანდატი ბაზიდან (ui/history.py).

ყოველ გახსნაზე თითოეულს Mandate service-თან ვამოწმებთ (POST /mandates/verify): ხელმოწერა, ვადა, სტატუსი.
"""
import streamlit as st

from ui import history
from ui.components.frame import frame
from ui.components.header import page_header
from ui.components.mandate import mandate_record, verdict
from ui.format import ORDER_DONE, gel
from ui.markup import esc, md
from ui.state import open_chat, require_user, verify_mandate

frame()
page_header("badge-check", "ჩემი მანდატები",
            "ყველაფერი, რაც დაადასტურეთ: ბიუჯეტი, მისამართი, რა იყიდა აგენტმა და ხელმოწერის შემოწმება.")

records = history.confirmed_mandates(require_user().id)
paid = [r for r in records if (r.payment or {}).get("status") in ORDER_DONE]
spent = sum((r.payment or {}).get("amount", {}).get("amount_minor", 0) for r in paid)
stats = [("დადასტურებული მანდატი", str(len(records))), ("გადახდილი", str(len(paid))), ("სულ გადახდილი", gel(spent))]
md('<div class="ag-stats">' + "".join(f'<div class="ag-stat"><div class="v ag-num">{esc(v)}</div>'
                                      f'<div class="k">{esc(k)}</div></div>' for k, v in stats) + "</div>")

if not records:
    md('<div class="ag-empty">ჯერ დადასტურებული მანდატი არ გაქვთ. დაიწყეთ საუბარი აგენტთან და დაადასტურეთ მიზანი.</div>')
    st.page_link("pages/agent.py", label="აგენტთან საუბარი", icon=":material/arrow_forward:")

left, right = st.columns(2, gap="medium")
for n, rec in enumerate(records):
    with left if n % 2 == 0 else right:
        if mandate_record(rec, verdict(verify_mandate(rec.intent)), n):
            open_chat(rec.chat_id)
            st.switch_page("pages/agent.py")
