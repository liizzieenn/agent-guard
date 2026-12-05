"""„რა ხდება შიგნით": აგენტის და Firewall-ის ჟურნალი მუქ პანელში. ტექსტი: ui/timeline.py, სტილი: styles/feed.css."""
import streamlit as st

from agent.loop import Session
from ui.markup import esc, md, nums
from ui.timeline import lines


def firewall_feed(s: Session) -> None:
    with st.container(key="feed"):
        md('<div class="ag-feed-head"><span class="ag-feed-title">რა ხდება შიგნით</span>'
           '<span class="ag-live">LIVE</span></div>')
        items = lines(s.events)
        if not items:
            md('<div class="ag-feed-empty">აქ გამოჩნდება აგენტის ყოველი ნაბიჯი და Firewall-ის გადაწყვეტილებები.</div>')
            return
        total = len(items)  # ახალი ზემოთ, ნომერი ქრონოლოგიური
        md("".join(f'<div class="ag-line {x.tone}"><span class="n">#{total - i:02d}</span>'
                   f'<span>{x.icon}</span><span>{nums(esc(x.text))}</span></div>'
                   for i, x in enumerate(reversed(items))))
