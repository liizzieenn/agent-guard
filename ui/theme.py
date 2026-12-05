"""იერსახე: ui/styles/*.css → ერთი <style> ბლოკი გვერდზე.

ფაილები ცალ-ცალკეა თემების მიხედვით და ამ რიგით იტვირთება (base-ის ცვლადებს ყველა იყენებს).
შრიფტები .streamlit/config.toml-შია დარეგისტრირებული ([[theme.fontFaces]]), ფაილები: ui/static/fonts/.
"""
from pathlib import Path

import streamlit as st

STYLES = Path(__file__).resolve().parent / "styles"
# base: ცვლადები · header: სათაური და ნაბიჯები · cards: დასტურის ბარათები · voucher: მანდატი
# feed: „რა ხდება შიგნით" · chrome: ჩატი და ღილაკები · sidebar: ისტორია · pages: მანდატები/უსაფრთხოება/შესახებ
# auth: შესვლა, ანგარიში · landing: სტუმრის დემო · stores: სანდო მაღაზიები · payment_methods: სატესტო ბარათები
# demo: დემოს სცენარები
ORDER = ("base", "header", "cards", "voucher", "feed", "chrome", "sidebar", "pages", "auth", "stores",
         "landing", "payment_methods", "demo")


def css() -> str:
    """ყოველ ჯერზე ფაილებიდან: CSS-ის ცვლილება სერვერის გადატვირთვის გარეშე ჩანს."""
    return "\n".join((STYLES / f"{name}.css").read_text(encoding="utf-8") for name in ORDER)


def inject() -> None:
    st.markdown(f"<style>{css()}</style>", unsafe_allow_html=True)
