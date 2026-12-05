"""პატარა HTML დამხმარეები ბარათებისა და პანელებისთვის. კლასები: ui/styles/*.css."""
import html
import re
from typing import Any

import streamlit as st

from ui.format import address, gel


def esc(x: Any) -> str:
    return html.escape(str(x))


def md(body: str) -> None:
    st.markdown(body, unsafe_allow_html=True)


def money(value: dict | int | None, bold: bool = False) -> str:
    """თანხა მონოსპეისით („265₾")."""
    text = f'<span class="ag-num">{gel(value)}</span>'
    return f"<b>{text}</b>" if bold else text


def nums(escaped: str) -> str:
    """უკვე escape-ებულ ტექსტში თანხები და პროცენტები მონოსპეისით („244₾", „6%")."""
    return re.sub(r"\d[\d.,]*(?:₾|%)", lambda m: f'<span class="ag-num">{m.group(0)}</span>', escaped)


def pill(text: str, tone: str) -> str:
    """სტატუსის ნიშანი: tone = ok | warn | block | info."""
    return f'<span class="ag-pill {tone}">{esc(text)}</span>'


def kv(rows: list[tuple[str, str]]) -> None:
    """გასაღები → მნიშვნელობა. მნიშვნელობა უკვე escape-ებული HTML-ია."""
    body = "".join(f'<div class="k">{esc(k)}</div><div>{v}</div>' for k, v in rows)
    md(f'<div class="ag-kv">{body}</div>')


def address_html(ship_to: dict | None) -> str:
    who, where = address(ship_to)
    return f"<b>{esc(who)}</b><br>{esc(where)}"


def initial(name: str) -> str:
    """ავატარის ასო. ქართულს .upper() მთავრულად აქცევს (შრიფტში არ არის), ამიტომ მხოლოდ ლათინურს ვადიდებთ."""
    first = name.strip()[:1] or "?"
    return esc(first.upper() if first.isascii() else first)
