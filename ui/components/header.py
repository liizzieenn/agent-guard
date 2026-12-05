"""გვერდის თავი: „აგენტის" სათაური, სხვა გვერდების სათაური და 5 ნაბიჯის ზოლი. სტილი: styles/header.css."""
import streamlit as st

from agent.loop import Session
from ui.components.icons import icon
from ui.markup import esc, md
from ui.state import paid

STEPS = ["მიზანი", "ბარათი", "ძებნა", "კალათა", "გადახდა"]


def hero() -> None:
    """„აგენტის" გვერდის სათაური ფარის ნიშნით."""
    md(f'<div class="ag-hero"><div class="ag-shield">{icon("shield-check")}</div><div>'
       '<div class="ag-brand">Agent Guard</div>'
       '<div class="ag-sub">სავაჭრო აგენტი, რომელიც იხდის მხოლოდ თქვენი დადასტურებული მანდატის ფარგლებში. '
       'ყოველ ნაბიჯს დამოუკიდებელი Firewall ამოწმებს.</div></div></div>')


def page_header(icon_name: str, title: str, sub: str) -> None:
    """დანარჩენი გვერდების სათაური: ხატულა, სახელი, ერთი წინადადება."""
    md(f'<div class="ag-hero"><div class="ag-shield">{icon(icon_name)}</div><div>'
       f'<div class="ag-brand">{esc(title)}</div><div class="ag-sub">{esc(sub)}</div></div></div>')


def home_link() -> None:
    """საჯარო გვერდების Agent Guard ნიშანი მთავარ გვერდზე აბრუნებს."""
    with st.container(key="home_link"):
        st.page_link("pages/landing.py", label="Agent Guard", icon=":material/shield:")


def progress(s: Session) -> tuple[int, int]:
    """(დასრულებული ნაბიჯების რაოდენობა, მიმდინარე ნაბიჯის ინდექსი ან -1)."""
    if paid(s):
        return len(STEPS), -1
    if s.carts:
        return 4, 4
    status = s.intent_status
    if status in {"active", "consumed"}:
        searched = any(e.get("kind") == "tool" and e.get("name") == "search_products" for e in s.events)
        return (3, 3) if searched else (2, 2)
    if status == "awaiting_funds":
        return 1, 1
    return 0, 0  # თავიდანვე „მიზანი" მიმდინარეა: მომხმარებელმა იცის, საიდან იწყება


def steps_bar(s: Session) -> None:
    done, now = progress(s)
    parts = []
    for i, name in enumerate(STEPS):
        cls = "done" if i < done else "now" if i == now else ""
        mark = "✓" if i < done else str(i + 1)
        parts.append(f'<div class="ag-step {cls}"><div class="dot">{mark}</div>{name}</div>')
        if i < len(STEPS) - 1:
            parts.append(f'<div class="ag-bar {"done" if i < done else ""}"></div>')
    md(f'<div class="ag-steps">{"".join(parts)}</div>')
