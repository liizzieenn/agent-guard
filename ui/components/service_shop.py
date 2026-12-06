"""ჩატის ქვეშ დასტურის ბარათი: „ჩქარას“ (საჭმელი, ყავა) ან Crypto Shop-ის შეკვეთა (pending kind "service_order").

ბარათს აგენტი ამზადებს request_service_order-ით (agent/service_tools.py); შეკვეთა იქმნება მხოლოდ ღილაკით
„ვადასტურებ“. ბარათის მონაცემები მხოლოდ მაღაზიას იგზავნება: არც ბაზაში, არც ჩატში, არც LLM-თან.
ლოგიკა: agent/service_shops.py. სტილი: styles/cards.css (.st-key-card_service_order).
"""
import httpx
import streamlit as st

from agent import service_shops
from agent.service_shops import ServiceShopError
from ui import addresses, devnet_wallets

CHQARA_TEST_CARD = "სატესტო ბარათი: 4111 1111 1111 1111 (ვადა მომავალი, CVC ნებისმიერი); 4000 0000 0000 0002 უარყოფილია."
CRYPTO_TEST_CARD = "სატესტო ბარათი: 4242 4242 4242 4242; ბოლოს 0002 = უარყოფილი."


def _gel(minor: int) -> str:
    lari, tetri = divmod(int(minor), 100)
    return f"{lari}.{tetri:02d} ₾" if tetri else f"{lari} ₾"


def _done(agent, text: str | None) -> None:
    """შედეგი აგენტს და ჩატს (act → finish_service_order → გადახატვა)."""
    from ui.state import act

    act(agent.finish_service_order, text)


def chqara_checkout(agent, offer: dict, default_quantity: int = 1) -> None:
    from ui.state import require_user

    user = require_user()
    st.markdown(f"**{offer['emoji']} {offer['name']}** · {offer['venue']} · {_gel(offer['price_minor'])}")
    token = st.context.cookies.get(service_shops.CHQARA_COOKIE)
    account = service_shops.chqara_account(token)
    if account is None:
        st.info("შეკვეთა თქვენი „ჩქარას“ ანგარიშით იქმნება. ჯერ შედით „ჩქარაში“, შემდეგ დაბრუნდით და განაახლეთ გვერდი.")
        st.link_button("„ჩქარაში“ შესვლა", service_shops.public_url("chqara") + "/", icon=":material/open_in_new:")
        st.markdown("[„ჩქარაში“ უკვე შევედი, განვაახლოთ](/agent)")
        return
    try:
        districts = service_shops.chqara_districts()
    except (httpx.HTTPError, ValueError, KeyError):
        st.error("„ჩქარა“ არ პასუხობს. სცადეთ ცოტა ხანში.")
        return
    quantity = st.number_input("რაოდენობა", 1, 20, int(default_quantity))
    district = st.selectbox("უბანი", districts)
    try:
        q = service_shops.chqara_quote(offer["venue_id"], offer["item_id"], int(quantity), district)
    except (ServiceShopError, httpx.HTTPError) as exc:
        st.error(str(exc) or "ფასი ვერ დაითვალა.")
        return
    st.markdown(f"ღირებულება {_gel(q['subtotal_minor'])} · მიტანა {q['delivery_percent']}% "
                f"{_gel(q['delivery_fee_minor'])} · **სულ {_gel(q['total_minor'])}** · ~{q['eta_minutes']} წთ")
    if not q["min_order_ok"]:
        st.warning(f"მინიმალური შეკვეთა ამ ადგილზე: {_gel(q['venue']['min_order_minor'])}.")
    saved = addresses.for_user(user.id)
    pick = st.selectbox("შენახული მისამართი", ["ახალი მისამართი"] + [f"{a.city}, {a.address_ka}" for a in saved])
    a = saved[[f"{x.city}, {x.address_ka}" for x in saved].index(pick)] if pick != "ახალი მისამართი" else None
    c1, c2 = st.columns(2)
    name = c1.text_input("სახელი", a.recipient_ka if a else account.get("name", ""))
    phone = c2.text_input("ტელეფონი", a.phone if a else account.get("phone", "") or "")
    city = c1.text_input("ქალაქი", a.city if a else "თბილისი")
    street = c2.text_input("ქუჩა", a.address_ka if a else "")
    house = c1.text_input("სახლის ნომერი")
    details = c2.text_input("სადარბაზო, სართული, ბინა", a.note_ka if a else "")
    method = st.radio("გადახდა", ["ნაღდით კურიერთან", "ბარათით"], horizontal=True)
    card = None
    if method == "ბარათით":
        st.caption(CHQARA_TEST_CARD)
        number = st.text_input("ბარათის ნომერი", max_chars=23)
        k1, k2 = st.columns(2)
        card = {"number": number, "expiry": k1.text_input("ვადა (MM/YY)", max_chars=5),
                "cvc": k2.text_input("CVC", max_chars=4, type="password")}
    if st.button(f"ვადასტურებ · {_gel(q['total_minor'])}", type="primary", width="stretch",
                 disabled=not q["min_order_ok"]):
        order = {"venue_id": offer["venue_id"], "items": [{"item_id": offer["item_id"], "quantity": int(quantity)}],
                 "district": district, "contact": {"name": name.strip(), "phone": phone.strip()},
                 "address": {"city": city.strip(), "street": street.strip(), "house_number": house.strip(),
                             "details": details.strip()},
                 "payment_method": "card" if card else "cash", "card": card, "note": ""}
        if not (order["contact"]["name"] and order["contact"]["phone"] and street.strip() and house.strip()):
            st.error("შეავსეთ სახელი, ტელეფონი, ქუჩა და სახლის ნომერი.")
            return
        try:
            done = service_shops.chqara_order(token, order)
        except ServiceShopError as exc:
            st.error(str(exc))
            return
        paid = "გადახდილია ბარათით" if done["payment_status"] == "paid" else "გადახდა კურიერთან, ნაღდით"
        _done(agent, f"✅ „ჩქარაში“ შეკვეთა მიღებულია: **{done['number']}**\n\n"
              f"- {offer['name']} × {int(quantity)} · {done['venue']['name']}\n"
              f"- სულ {_gel(done['total_minor'])} (მიტანა {_gel(done['delivery_fee_minor'])}) · {paid}\n"
              f"- მიტანა ~{done['eta_minutes']} წთ · {city.strip()}, {street.strip()} {house.strip()}\n\n"
              f"[სტატუსის ნახვა „ჩქარაში“]({service_shops.public_url('chqara')}/)")


def crypto_checkout(agent, coin: dict, limits: dict, default_gel: float | None = None) -> None:
    from ui.state import require_user

    st.markdown(f"**{coin['symbol']}** · {coin['name']} · 1 {coin['symbol']} ≈ {coin['gel']:,.2f} ₾")
    low, high = float(limits.get("min_gel") or 5), float(limits.get("max_gel") or 5000)
    start = min(high, max(low, float(default_gel or 20.0)))
    gel = st.number_input("თანხა ლარებში", low, high, start, step=5.0)
    fee = float(limits.get("fee_percent") or 0)
    st.caption(f"საკომისიო {fee:g}% · მიიღებთ ≈ {gel * (1 - fee / 100) / coin['gel']:.6f} {coin['symbol']}"
               + ("" if limits.get("live") else " · საცდელი კურსი"))
    address = None
    wallet = devnet_wallets.address_for_user(require_user().id) if coin["symbol"] == "SOL" else None
    if wallet and st.checkbox(f"გაგზავნა ჩემს Devnet საფულეზე ({wallet[:4]}…{wallet[-4:]})", value=True):
        address = wallet
    st.caption(CRYPTO_TEST_CARD)
    number = st.text_input("ბარათის ნომერი", max_chars=23)
    if st.button(f"ვადასტურებ · {gel:,.2f} ₾", type="primary", width="stretch"):
        try:
            r = service_shops.crypto_buy(coin["symbol"], round(gel, 2), number.strip(), address,
                                         st.context.cookies.get(service_shops.CRYPTO_COOKIE))
        except ServiceShopError as exc:
            st.error(str(exc))
            return
        where = (f"გაიგზავნა თქვენს Devnet საფულეზე ([ტრანზაქცია]({r['explorer']}))" if r.get("tx")
                 else "ჩაირიცხა Crypto Shop-ის შიდა ბალანსზე")
        _done(agent, f"✅ Crypto Shop: ნაყიდია **{r['amount']} {r['symbol']}** ({gel:,.2f} ₾, საკომისიო {r['fee_gel']:.2f} ₾).\n\n"
              f"{where}." + (f"\n\n{r['note']}" if r.get("note") else ""))


def service_order_card(agent, p: dict) -> None:
    """აგენტის მომზადებული შეკვეთა: მომხმარებელი ავსებს, ამოწმებს და ადასტურებს ან აუქმებს."""
    with st.container(border=True, key="card_service_order"):
        if p["shop"] == "chqara":
            st.markdown("**შეკვეთა · ჩქარა**")
            chqara_checkout(agent, p["offer"], p.get("quantity") or 1)
        else:
            st.markdown("**ყიდვა · Crypto Shop**")
            crypto_checkout(agent, p["coin"], p.get("limits") or {}, p.get("gel"))
        if st.button("გაუქმება", key="service_order_cancel"):
            _done(agent, None)
