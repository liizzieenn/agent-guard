"""„ჩვენ შესახებ“: პროექტი, გუნდის წევრები და ტექნოლოგიები."""
from dataclasses import dataclass
from urllib.parse import urlsplit

import streamlit as st

from ui.components.frame import frame
from ui.components.header import page_header
from ui.components.icons import icon
from ui.markup import esc, md


@dataclass(frozen=True)
class Member:
    name: str
    linkedin: str = ""
    photo: str = ""  # დამოწმებული საჯარო ფოტო, ატვირთული ლოკალურად ui/static/img/team/


TEAM = (
    Member("ლიზი დეკანოზიშვილი", "https://www.linkedin.com/in/lizidekanozishvili"),
    Member("ლევან ნამიჩეიშვილი", "https://ge.linkedin.com/in/levan-namitcheishvili-884b4125a"),
    Member("ანრი არკანია", "https://ge.linkedin.com/in/anri-arkania-150972296"),
    Member("ოთარ კუხიანიძე", "https://ge.linkedin.com/in/otar-kukhianidze-51b009237"),
)
TECH = ["Claude", "AP2-სტილის მანდატები", "MCP მაღაზიები", "TBC Checkout", "FastAPI", "Streamlit", "SQLite"]


def _member(member: Member) -> str:
    label = esc(member.name)
    initials = esc("".join(word[0] for word in member.name.split()[:2]))
    photo = (f'<img class="ag-team-photo" src="/app/static/img/team/{esc(member.photo)}" alt="" width="96" height="96">'
             if member.photo and member.photo.rsplit(".", 1)[-1] in {"avif", "jpg", "jpeg", "png", "webp"}
             and "/" not in member.photo and "\\" not in member.photo
             else f'<span class="ag-team-initials" aria-hidden="true">{initials}</span>')
    url = urlsplit(member.linkedin)
    linkedin = ""
    if (url.scheme == "https" and url.hostname in {"www.linkedin.com", "ge.linkedin.com", "linkedin.com"}
            and url.netloc == url.hostname and url.path.startswith("/in/") and url.path.removeprefix("/in/").strip("/")):
        linkedin = (f'<a class="ag-team-linkedin" href="{esc(member.linkedin)}" target="_blank" '
                    f'rel="noopener noreferrer" aria-label="{label} · LinkedIn" title="LinkedIn">'
                    '<span aria-hidden="true">in</span></a>')
    return (f'<article class="ag-member"><div class="ag-team-avatar">{photo}</div>'
            f'<h3 class="t">{label}</h3>{linkedin}</article>')

frame(public=True, workspace=False)
with st.container(key="public_about"):
    st.page_link("pages/landing.py", label="მთავარ გვერდზე დაბრუნება", icon=":material/arrow_back:")
    page_header("users", "ჩვენ შესახებ", "ვინ ვართ და რატომ ავაშენეთ Agent Guard.")

md(f'<div class="ag-about"><div class="ag-about-main">{icon("target")}<div>'
   '<div class="t">მიზანი</div>'
   '<p>AI აგენტებს უკვე შეუძლიათ ჩვენ ნაცვლად ყიდვა. Agent Guard აჩვენებს, როგორ შეიძლება ეს უსაფრთხოდ: '
   'აგენტი მოქმედებს მხოლოდ თქვენ მიერ დადასტურებულ ფარგლებში, ყოველ ნაბიჯს დამოუკიდებელი Firewall ამოწმებს, '
   'ფულს კი ბანკი რთავს მხოლოდ ზუსტ თანხაზე.</p></div></div>'
   f'<div class="ag-about-side">{icon("calendar")}<div><div class="t">GAIA ჰაკათონი</div>'
   '<p>5–6 დეკემბერი, 2026</p></div></div></div>')

md('<section class="ag-team-section" aria-labelledby="ag-team-heading">'
   '<h2 class="ag-section" id="ag-team-heading">გუნდი</h2><div class="ag-grid team">'
   + "".join(_member(member) for member in TEAM) + "</div></section>")

md('<div class="ag-section">ტექნოლოგიები</div><div class="ag-chips">'
   + "".join(f"<span>{esc(t)}</span>" for t in TECH) + "</div>")
