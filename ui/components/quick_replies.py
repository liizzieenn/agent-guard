"""Chat buttons for explicit choices; never confirmation widgets."""
import re

import streamlit as st

from agent.loop import THERMOS_QUESTION
from ui.state import queue_chat_action

_MARKER = re.compile(r"(?:^|(?<=\n)|(?<=\?))[^\S\n]*(?:\*\*)?არჩევანი\s*:(?:\*\*)?[^\S\n]*(.+?)\s*\Z", re.IGNORECASE)
_BLOCK = re.compile(r"დაადასტურ|დადასტურებ|ვადასტურ|გადავიხად|გადახდას|შევუკვეთ|შეკვეთას|"
                    r"მისამართ|ტელეფონ|ბარათ|გავაუქმ|შევიძინო|პაროლ|კოდს", re.IGNORECASE)
_NO_NEUTRAL = {"დიახ", "არა", "კი", "ოკ", "ok", "yes", "no"}


def _label(value: str) -> str:
    return value.strip().strip("*`„“”\"").strip()


def explicit_choices(text: str) -> tuple[str, ...]:
    """Only the final labeled line. No inferred product variants or amounts."""
    match = _MARKER.search(text.strip())
    if not match:
        return ()
    items = tuple(dict.fromkeys(_label(p) for p in match.group(1).split("|")))
    if not 2 <= len(items) <= 4:
        return ()
    if any(not 2 <= len(p) <= 35 or not re.fullmatch(r"[\w\s.,₾%/()·+–-]+", p)
           or p.casefold() in _NO_NEUTRAL or _BLOCK.search(p) for p in items):
        return ()
    return items


def suggestions(text: str) -> tuple[tuple[str, str], ...]:
    if text.strip() == THERMOS_QUESTION:
        # Presets for this one built-in question, not claims of current stock.
        return (
            ("0.5 ლ · 50 ₾-მდე", "0.5 ლიტრიანი მინდა, 50 ლარამდე."),
            ("0.75 ლ · 70 ₾-მდე", "0.75 ლიტრიანი მინდა, 70 ლარამდე."),
            ("1 ლ · 100 ₾-მდე", "1 ლიტრიანი მინდა, 100 ლარამდე."),
            ("მოცულობა არ აქვს მნიშვნელობა", "მოცულობას მნიშვნელობა არ აქვს. ბიუჯეტი ჯერ არ დამიდგენია."),
        )
    questions = [m.group(0).strip() for m in re.finditer(r"[^.!?\n]*\?", text)]
    if not questions:
        return ()
    question = questions[-1].casefold()
    if _BLOCK.search(question):
        return ()
    criteria = ("ფერ", "ზომ", "ბიუჯეტ", "მოცულობ", "მოდელ", "ყავ", "სასმელ", "ვარიანტ",
                "დაბრუნებ", "გეგმ", "რაოდენობ", "ტიპ", "ვისთვის", "არჩევ", "შედარ")
    choices = explicit_choices(text)
    if choices and any(term in question for term in criteria):
        return tuple((x, x) for x in choices)
    if "ფერ" in question:
        return (("ნებისმიერი ფერი", "ფერს მნიშვნელობა არ აქვს."),)
    if "მოცულობ" in question:
        return (("ნებისმიერი მოცულობა", "მოცულობას მნიშვნელობა არ აქვს."),)
    if "ბიუჯეტ" in question:
        return (("ბიუჯეტი ჯერ არ მაქვს", "ბიუჯეტი ჯერ არ დამიდგენია."),)
    if "დაბრუნებ" in question and ("მნიშვნელ" in question or "გჭირდ" in question):
        return (
            ("დაბრუნება მნიშვნელოვანია", "დაბრუნების შესაძლებლობა ჩემთვის მნიშვნელოვანია."),
            ("არ არის აუცილებელი", "დაბრუნების შესაძლებლობა აუცილებელი არ არის."),
        )
    return ()



def display_reply(text: str) -> str:
    """Hide the reply-options wire format, preserving the actual assistant question."""
    clean = text.strip()
    marker = _MARKER.search(clean)
    if marker and explicit_choices(clean) and suggestions(clean):
        return clean[:marker.start()].rstrip()
    return text


def quick_replies(agent, messages, pending: bool) -> None:
    if agent is None or pending or not messages or messages[-1][0] != "assistant":
        return
    options = suggestions(messages[-1][1])
    if not options:
        return
    with st.container(key="quick_replies"):
        st.caption("სწრაფი პასუხი")
        columns = st.columns(min(len(options), 3), gap="small")
        for i, (label, answer) in enumerate(options):
            columns[i % len(columns)].button(
                label, key=f"quick_reply_{len(messages)}_{i}", width="stretch", type="secondary",
                on_click=queue_chat_action, args=(agent.send, (answer,), answer, st.session_state.chat_id),
            )
