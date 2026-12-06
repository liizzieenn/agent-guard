"""Product cards from inspected merchant results, never from generated product data."""
import re

import streamlit as st

from agent.loop import ShoppingAgent, Session
from common.merchants import merchant_name
from ui.state import queue_chat_action


def _markdown_literal(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()<>!#|~])", r"\\\1", value)


def product_recommendations(agent: ShoppingAgent | None, s: Session) -> None:
    cards = [card for card in s.recommendations
             if (card["merchant_id"], card["sku"]) != s.selected_offer
             and (agent is None or card["merchant_id"] in agent.merchants.ids)][:3]
    if not cards or s.pending:
        return
    with st.container(key="product_recommendations"):
        st.caption("შეთავაზებები · მიტანის გარეშე")
        for col, card in zip(st.columns(len(cards)), cards):
            mid, sku = card["merchant_id"], card["sku"]
            with col.container(border=True):
                photo = card.get("photo")
                # Revalidate saved cards before rendering an image URL.
                product = s.products.get((mid, sku)) or {}
                if photo and photo == ShoppingAgent._catalog_photo(mid, product.get("images")):
                    st.image(photo, width="stretch")
                title = card["title_ka"]
                st.markdown(f"**{_markdown_literal(title)}**")
                st.caption(merchant_name(mid))
                amount = card.get("amount_minor")
                if type(amount) is int and amount >= 0:
                    lari, tetri = divmod(amount, 100)
                    st.markdown(f"**{lari}.{tetri:02d} ₾**" if tetri else f"**{lari} ₾**")
                else:
                    st.caption("ფასი ვერ დადასტურდა")
                quick = (mid, sku) in s.quick_offer_keys
                label = "არჩევა" if quick else "განვიხილოთ"
                if agent is not None:
                    select = agent.select_quick_offer if quick else agent.select_recommendation
                    st.button(label, key=f"choose_offer_{mid}_{sku}", width="stretch",
                              on_click=queue_chat_action, args=(select, (mid, sku), f"{label}: {title}",
                                                               st.session_state.chat_id))
