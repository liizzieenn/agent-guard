"""Product cards from inspected merchant results, never from generated product data."""
import re

import streamlit as st

from agent.loop import ShoppingAgent, Session
from common.merchants import checkout_allowed, merchant_name
from ui.state import queue_chat_action


def _markdown_literal(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()<>!#|~])", r"\\\1", value)


def product_recommendations(agent: ShoppingAgent | None, s: Session) -> None:
    """Cards stay on screen (with photos) while the agent works or waits; buttons only when it is idle."""
    start_checkout = getattr(agent, "start_selected_checkout", None)
    if not callable(start_checkout) and getattr(agent, "checkout_forms", False):
        # Streamlit can reload this module while a tab still holds the old agent.
        implementation = getattr(ShoppingAgent, "start_selected_checkout", None)
        if callable(implementation):
            start_checkout = implementation.__get__(agent)
    cards = [card for card in s.recommendations
             if agent is None or card["merchant_id"] in agent.merchants.ids]
    # The chosen item keeps its card and photo (first), the rest follow
    cards = sorted(cards, key=lambda c: (c["merchant_id"], c["sku"]) != s.selected_offer)[:3]
    if s.pending:
        agent = None  # read-only: photo and price stay, no buttons
    if agent is not None and callable(start_checkout) and getattr(agent, "checkout_forms", False) and s.selected_offer:
        mid, sku = s.selected_offer
        if checkout_allowed(mid) and s.intent_status not in {"active", "awaiting_funds"}:
            st.button("მინდა ყიდვა", key=f"buy_selected_{mid}_{sku}", type="primary",
                      on_click=queue_chat_action, args=(start_checkout, (mid, sku),
                                                       "მინდა ამ ნივთის ყიდვა", st.session_state.chat_id))
    if not cards:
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
                if (mid, sku) == s.selected_offer:
                    st.caption("✓ არჩეული")
                    continue
                quick = (mid, sku) in s.quick_offer_keys
                label = "არჩევა" if quick else "განვიხილოთ"
                if agent is not None:
                    if (callable(start_checkout) and getattr(agent, "checkout_forms", False) and checkout_allowed(mid)
                            and s.intent_status not in {"active", "awaiting_funds"}):
                        st.button("მინდა ყიდვა", key=f"buy_offer_{mid}_{sku}", type="primary", width="stretch",
                                  on_click=queue_chat_action,
                                  args=(start_checkout, (mid, sku),
                                        f"მინდა ყიდვა: {title}", st.session_state.chat_id))
                    select = agent.select_quick_offer if quick else agent.select_recommendation
                    st.button(label, key=f"choose_offer_{mid}_{sku}", width="stretch",
                              on_click=queue_chat_action, args=(select, (mid, sku), f"{label}: {title}",
                                                               st.session_state.chat_id))
