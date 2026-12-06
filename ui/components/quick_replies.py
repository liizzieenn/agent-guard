"""Contextual chat shortcuts; they only send text, never confirm or pay."""
import re

import streamlit as st

from ui.state import act


def suggestions(text: str) -> tuple[tuple[str, str], ...]:
    # Only explicit questions, not recommendations, warnings or checkout notices.
    questions = " ".join(
        part.rsplit(".", 1)[-1] for part in text.casefold().split("?")[:-1]
    )
    if not questions or any(term in questions for term in (
        "დაადასტურ", "ვადასტურ", "გადავიხად", "შევუკვეთ", "მისამართ",
        "ტელეფონ", "ბარათ", "გავაუქმ", "შევიძინო",
    )):
        return ()
    if "მოცულობ" in questions and "ბიუჯეტ" in questions:
        return (
            ("0.5 ლ · 50 ₾-მდე", "0.5 ლიტრიანი მინდა, 50 ლარამდე."),
            ("0.75 ლ · 70 ₾-მდე", "0.75 ლიტრიანი მინდა, 70 ლარამდე."),
            ("1 ლ · 100 ₾-მდე", "1 ლიტრიანი მინდა, 100 ლარამდე."),
            ("მოცულობა არ აქვს მნიშვნელობა", "მოცულობას მნიშვნელობა არ აქვს. ბიუჯეტი ჯერ არ დამიდგენია."),
        )
    if "ბიუჯეტ" in questions or re.search(r"რამდენ\w* (?:ლარ|გადახდ)", questions):
        return tuple((f"{x} ₾-მდე", f"ჩემი ბიუჯეტია {x} ლარამდე.") for x in (25, 50, 100))
    if "მოცულობ" in questions or "რამდენლიტრ" in questions:
        return tuple((f"{x} ლ", f"{x} ლიტრიანი მინდა.") for x in ("0.5", "0.75", "1")) + (
            ("არ აქვს მნიშვნელობა", "მოცულობას მნიშვნელობა არ აქვს."),
        )
    if re.search(r"(?:^|\W)ფერ(?:ი|ის|ზე|ს|ები)(?:\W|$)", questions):
        return (
            ("შავი", "შავი ფერი მირჩევნია."), ("მუქი ლურჯი", "მუქი ლურჯი ფერი მირჩევნია."),
            ("ნებისმიერი ფერი", "ფერს მნიშვნელობა არ აქვს."),
        )
    if "დაბრუნებ" in questions and ("მნიშვნელ" in questions or "გჭირდ" in questions):
        return (
            ("დაბრუნება მნიშვნელოვანია", "დაბრუნების შესაძლებლობა ჩემთვის მნიშვნელოვანია."),
            ("არ არის აუცილებელი", "დაბრუნების შესაძლებლობა აუცილებელი არ არის."),
        )
    if "ყავ" in questions and any(term in questions for term in ("როგორ", "რომელ", "ტიპ")):
        return tuple((x, f"{x} მინდა.") for x in ("კაპუჩინო", "ლატე", "ამერიკანო"))
    return ()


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
            if columns[i % len(columns)].button(label, key=f"quick_reply_{len(messages)}_{i}",
                                                width="stretch", type="secondary"):
                act(agent.send, answer, user_text=answer)
