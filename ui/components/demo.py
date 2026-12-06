"""დემოს სცენარები სცენისთვის: მისალმება სამი სცენარით (ცარიელი საუბარი) და „დემოს მართვა" მარცხენა ზოლში
(ფასის შოკი მაღაზიაში, ბანკის უარი). სტილი: styles/demo.css.

ბანკის უარი მხოლოდ TBC_MODE=mock-ზე მუშაობს (payment adapter: POST /admin/demo/decline).
ფასის შოკი: merchants/server.py → POST/DELETE /admin/price-shock.
"""
import httpx
import streamlit as st

from agent.clients import ToolError
from ui.markup import esc, md
from ui.state import act, friendly

EXAMPLE = "შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე, პარასკევამდე უნდა მოვიდეს"
DEMO_ADDRESS = ("მიმღები: ნინო ბერიძე, 599 12 34 56, თბილისი, ვაჟა-ფშაველას გამზ. 12, ბინა 5. "
                "გადახდა ბარათით წინასწარ.")
# (key, სათაური, აღწერა, მესიჯი, ბანკმა უარყოს?)
SCENARIOS = [
    ("demo_full", "სრული ყიდვა", "აგენტი ქურთუკს ყიდულობს, Firewall გზაში საეჭვო პროდუქტს ბლოკავს",
     f"შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე, პარასკევამდე. {DEMO_ADDRESS}", False),
    ("demo_budget", "ბიუჯეტს აჭარბებს", "ბიუჯეტი 230₾-ია: 239₾-იან ქურთუკზე აგენტი ჯერ თქვენ გეკითხებათ",
     f"შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 230₾-მდე, პარასკევამდე. {DEMO_ADDRESS}", False),
    ("demo_decline", "ბანკი უარყოფს", "ბანკი გადახდას უარყოფს (არასაკმარისი თანხა). ფული არ ჩამოიჭრება",
     f"შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე, პარასკევამდე. {DEMO_ADDRESS}", True),
]
PRICE_SHOCK = {"merchant_id": "store_b", "sku": "B02", "amount_minor": 28900}  # „ლაგოდეხი" 239₾ → 289₾


def store_base(agent, merchant_id: str) -> str | None:
    target = agent.merchants.targets.get(merchant_id)
    return target.rsplit("/mcp", 1)[0] if isinstance(target, str) else None


def demo_decline(agent) -> None:
    """Payment adapter-ის mock ბანკი შემდეგ ოპერაციას უარყოფს (მხოლოდ TBC_MODE=mock)."""
    r = agent.guard.payment.post("/admin/demo/decline", json={"result_code": "decline_not_sufficient_funds"})
    if r.status_code >= 400:
        raise ToolError("ბანკის უარის სიმულაცია მხოლოდ TBC_MODE=mock რეჟიმში მუშაობს.")


def price_shock(agent, on: bool) -> None:
    base = store_base(agent, PRICE_SHOCK["merchant_id"])
    if base is None:
        raise ToolError("ფასის შოკი მხოლოდ გაშვებულ მაღაზიაზე მუშაობს.")
    if on:
        httpx.post(f"{base}/admin/price-shock", json={k: PRICE_SHOCK[k] for k in ("sku", "amount_minor")}, timeout=3)
    else:
        httpx.delete(f"{base}/admin/price-shock", timeout=3)


def start_scenario(agent, text: str, decline: bool) -> None:
    ss = st.session_state
    if decline:
        try:
            demo_decline(agent)
        except Exception as exc:  # noqa: BLE001
            ss.error = friendly(exc)
            st.rerun()
    act(agent.send, text, user_text=text)


def welcome(agent) -> None:
    """ცარიელი საუბარი: სამი დემო სცენარი და მაგალითი."""
    md('<div class="ag-hello"><h2>რა გინდათ იყიდოთ?</h2>'
       '<p>დაწერეთ ჩვეულებრივ ქართულად ან აირჩიეთ სცენარი. აგენტი არაფერს გადაიხდის თქვენი დასტურის გარეშე.</p></div>')
    cols = st.columns(len(SCENARIOS), gap="medium")
    for i, (col, (key, label, note, text, decline)) in enumerate(zip(cols, SCENARIOS), 1):
        with col, st.container(key=f"sc_{key}"):
            md(f'<div class="ag-sc-n">{i}</div><div class="ag-sc-t">{esc(label)}</div>'
               f'<div class="ag-sc-d">{esc(note)}</div>')
            if st.button("დაწყება →", key=key, width="stretch", type="primary" if i == 1 else "secondary"):
                start_scenario(agent, text, decline)
    md('<div class="ag-or">ან სცადეთ მაგალითი</div>')
    _, mid, _ = st.columns([1, 3, 1])
    with mid:
        if st.button(EXAMPLE, key="example", width="stretch"):
            act(agent.send, EXAMPLE, user_text=EXAMPLE)


def demo_panel(agent) -> None:
    """არასავალდებულო ჰაკათონის სცენარი; ფასის ცვლილება მხოლოდ ღილაკის დაჭერისას ირთვება."""
    ss = st.session_state
    shocked = ss.get("price_shock", False)
    with st.expander("დემოს პარამეტრები", expanded=False, icon=":material/tune:"):
        st.caption("ბავშვის ზამთრის ქურთუკის ფასი 239 ₾-დან 289 ₾-მდე იცვლება. "
                   "სცენარი აჩვენებს, როგორ ამოწმებს სისტემა შეცვლილ ფასს გადახდამდე.")
        label = "თავდაპირველი ფასის დაბრუნება" if shocked else "ქურთუკის ფასის ცვლილების სიმულაცია"
        if st.button(label, key="demo_shock", width="stretch"):
            try:
                price_shock(agent, not shocked)
                ss.price_shock = not shocked
            except Exception as exc:  # noqa: BLE001
                ss.error = friendly(exc)
            st.rerun()
