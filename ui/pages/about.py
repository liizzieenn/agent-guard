"""გვერდი „ჩვენ შესახებ": პროექტი, ჰაკათონი, გუნდი, ტექნოლოგიები. სტილი: styles/pages.css.

შესავსებია: TEAM (სახელი, როლი, რაზე მუშაობდა). ცარიელი ველები ეკრანზე „შეივსება" სახით ჩანს.
"""
from ui.components.frame import frame
from ui.components.header import home_link, page_header
from ui.components.icons import icon
from ui.markup import esc, md

# TODO: გუნდის ინფორმაცია. თითო ხაზი = ერთი წევრი: (სახელი გვარი, როლი, რაზე მუშაობდა)
TEAM: list[tuple[str, str, str]] = [
    ("", "", ""),
    ("", "", ""),
    ("", "", ""),
    ("", "", ""),
]
TECH = ["Claude", "AP2-სტილის მანდატები", "MCP მაღაზიები", "TBC Checkout", "FastAPI", "Streamlit", "SQLite"]
TODO = '<span class="ag-todo">შეივსება</span>'

frame(public=True)
home_link()
page_header("users", "ჩვენ შესახებ", "ვინ ვართ და რატომ ავაშენეთ Agent Guard.")

md(f'<div class="ag-about"><div class="ag-about-main">{icon("target")}<div>'
   '<div class="t">მიზანი</div>'
   '<p>AI აგენტებს უკვე შეუძლიათ ჩვენ ნაცვლად ყიდვა. Agent Guard აჩვენებს, როგორ შეიძლება ეს უსაფრთხოდ: '
   'აგენტი მოქმედებს მხოლოდ თქვენ მიერ დადასტურებულ ფარგლებში, ყოველ ნაბიჯს დამოუკიდებელი Firewall ამოწმებს, '
   'ფულს კი ბანკი რთავს მხოლოდ ზუსტ თანხაზე.</p></div></div>'
   f'<div class="ag-about-side">{icon("calendar")}<div><div class="t">GAIA ჰაკათონი</div>'
   '<p>5–6 დეკემბერი, 2026</p></div></div></div>')

md('<div class="ag-section">გუნდი</div><div class="ag-grid team">'
   + "".join(f'<div class="ag-member"><div class="ag-avatar">{esc(name[:1]) or "?"}</div>'
             f'<div class="t">{esc(name) or TODO}</div><div class="r">{esc(role) or TODO}</div>'
             f'<div class="d">{esc(work)}</div></div>' for name, role, work in TEAM)
   + "</div>")

md('<div class="ag-section">ტექნოლოგიები</div><div class="ag-chips">'
   + "".join(f"<span>{esc(t)}</span>" for t in TECH) + "</div>")
