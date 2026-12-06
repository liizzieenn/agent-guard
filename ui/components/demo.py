"""დემოს სცენარები სცენისთვის: მისალმება სამი სცენარით (ცარიელი საუბარი) და „დემოს მართვა" მარცხენა ზოლში
(ფასის შოკი მაღაზიაში, ბანკის უარი). სტილი: styles/demo.css.

ბანკის უარი მხოლოდ TBC_MODE=mock-ზე მუშაობს (payment adapter: POST /admin/demo/decline).
ფასის შოკი: merchants/server.py → POST/DELETE /admin/price-shock.
"""
import httpx
import streamlit as st

from agent.clients import ToolError
from common.merchants import site_url, solana_store_demo_enabled
from ui.markup import esc, md
from ui.state import act, friendly, queue_chat_action

EXAMPLE = "მაჩვენე თერმოსები მაღაზია „ყველაფერში“."
CRYPTO_EXAMPLE = "მაჩვენე SOL-ის ფასი Crypto Shop-ში."
GIFT_EXAMPLE = "საჩუქარს ვეძებ. მაჩვენე რამდენიმე ნივთი ფოტოებით."
# (widget key, title, short description, prompt)
SCENARIOS = (
    ("demo_shop", "შოპინგი", "შეადარე ბავშვის ზამთრის ქურთუკები 250 ₾-მდე.",
     "შვილს ზამთრის ქურთუკი მინდა, 128 ზომა. ბიუჯეტი მიტანიანად 250 ₾ მაქვს. "
     "მაჩვენე ვარიანტები და შეკვეთამდე მკითხე."),
    ("demo_food", "საჭმლისა და ყავის შეკვეთა", "ერთი კაპუჩინო და კრუასანი, მიტანიანად 25 ₾-მდე.",
     "ერთი კაპუჩინო და ერთი კრუასანი მინდა. მიტანიანად მაქსიმუმ 25 ₾ მაქვს. "
     "თუ ხელმისაწვდომია, შემომთავაზე ვარიანტი და შეკვეთამდე მკითხე."),
    ("demo_subscription", "ფილმების ან მუსიკის გამოწერა", "დაგეგმე ყოველთვიური გამოწერა გააქტიურების გარეშე.",
     "მინდა ფილმების სტრიმინგის ყოველთვიური გეგმა, მაქსიმუმ 25 ₾ თვეში. "
     "დამეხმარე, შევარჩიო პირობები. თუ ფასი უცნობია, მკითხე. არაფერი გაააქტიურო."),
)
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


def _enqueue_welcome_action(method: str, text: str, chat_id: str) -> None:
    agent = st.session_state.get("agent")
    if agent is not None:
        queue_chat_action(getattr(agent, method), (text,), text, chat_id)


def welcome() -> None:
    """ცარიელი საუბარი: სამი დემო სცენარი და მაგალითი."""
    md('<div class="ag-hello">'
       '<span class="ag-hello-kicker">Agent Guard</span>'
       '<h2>რა გინდათ იყიდოთ?</h2>'
       '<p>დაწერეთ, რას ეძებთ, ან დაიწყეთ ერთ-ერთი მაღაზიიდან.</p>'
       '</div>')
    chat_id = st.session_state.chat_id
    if solana_store_demo_enabled() and site_url("store_main") == "http://localhost:8800":
        with st.container(border=True):
            st.markdown("**Solana Devnet · საცდელი შეკვეთა**")
            st.caption("მოძებნეთ ნებისმიერი ნივთი მაღაზიის კატალოგში. კალამი მხოლოდ ერთი მაგალითია.")
            st.caption("შეკვეთის ჯამს მიტანიანად გაჩვენებთ. გადარიცხვა მხოლოდ სატესტო ქსელზეა.")
            st.button("მაჩვენე კალამი", key="solana_pen_demo", type="primary",
                      on_click=_enqueue_welcome_action, args=("send", "მაჩვენე კალამი", chat_id))

    stores = (
        ("retail", "01 · ნივთები", "ყველაფერი", "ნივთების ფოტოები, ფასები და ხელმისაწვდომი ვარიანტები.",
         "მაჩვენე თერმოსები", "example", "quick_thermos_search", EXAMPLE),
        ("food", "02 · საკვები და ყავა", "ჩქარა", "ადგილობრივი მენიუები და ფასები. მიტანა ცალკე ითვლება.",
         "მაჩვენე ყავა და კრუასანი", "demo_food", "send", SCENARIOS[1][3]),
        ("crypto", "03 · კრიპტო", "Crypto Shop", "ფასები ლარში და საცდელი ყიდვა. რეალური აქტივი არ იყიდება.",
         "მაჩვენე SOL-ის ფასი", "demo_crypto", "send", CRYPTO_EXAMPLE),
    )
    with st.container(key="shop_discovery"):
        for col, (slug, category, label, note, action, key, method, prompt) in zip(
            st.columns(len(stores), gap="small"), stores
        ):
            with col, st.container(key=f"sc_{slug}"):
                md(f'<div><span class="ag-sc-category">{esc(category)}</span>'
                   f'<div class="ag-sc-t">{esc(label)}</div>'
                   f'<div class="ag-sc-d">{esc(note)}</div></div>')
                st.button(action, key=key, width="stretch", type="primary",
                          on_click=_enqueue_welcome_action, args=(method, prompt, chat_id))
        md('<p class="ag-discover-note">ეს ღილაკები მხოლოდ ძებნას იწყებს. '
           'სატესტო შეკვეთისთვის პირობებს და გადახდის არჩევანს ცალკე ნახავთ.</p>')

    with st.expander("სხვა მაგალითები"):
        with st.container(key="extra_examples"):
            for col, scenario in zip(st.columns(3, gap="small"), (SCENARIOS[0], SCENARIOS[2], None)):
                with col:
                    if scenario is None:
                        st.button("საჩუქრის იდეები ფოტოებით", key="gift_example", width="stretch",
                                  on_click=_enqueue_welcome_action, args=("quick_gift_search", GIFT_EXAMPLE, chat_id))
                    else:
                        key, label, _, prompt = scenario
                        st.button(label, key=key, width="stretch", type="primary",
                                  on_click=_enqueue_welcome_action, args=("send", prompt, chat_id))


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
