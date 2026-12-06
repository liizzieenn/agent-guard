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


_ITEM = re.compile(r"^\s*(?:[-•*]|\d+[.)])\s+(?:\*\*)?(.+?)(?:\*\*)?\s*$")


def _ok(items: tuple[str, ...]) -> bool:
    return 2 <= len(items) <= 4 and all(
        2 <= len(p) <= 35 and re.fullmatch(r"[\w\s.,₾%/()·+–-]+", p)
        and p.casefold() not in _NO_NEUTRAL and not _BLOCK.search(p) for p in items)


def listed_choices(text: str) -> tuple[str, ...]:
    """Options the assistant already wrote out: a short list right before the last question, or „ა თუ ბ?“."""
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    if not lines or not lines[-1].rstrip().endswith("?"):
        return ()
    items = []
    for ln in reversed(lines[:-1]):
        m = _ITEM.match(ln)
        if not m:
            break
        items.insert(0, _label(m.group(1).split(" — ")[0].split(": ")[0]))
    if items:
        found = tuple(dict.fromkeys(items))
        return found if _ok(found) else ()
    q = re.split(r"[.!:]\s+", lines[-1].rstrip("? "))[-1]
    parts = [_label(x) for x in re.split(r"\s+თუ\s+|,\s*", q)]
    if len(parts) >= 2 and " თუ " in q and all(len(x.split()) <= 4 for x in parts):
        found = tuple(dict.fromkeys(parts))
        return found if _ok(found) else ()
    return ()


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
    choices = explicit_choices(text) or listed_choices(text)
    if choices:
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
        columns = st.columns(len(options), gap="small")
        for i, (label, answer) in enumerate(options):
            columns[i].button(
                label, key=f"quick_reply_{len(messages)}_{i}", width="stretch", type="secondary",
                on_click=queue_chat_action, args=(agent.send, (answer,), answer, st.session_state.chat_id),
            )
