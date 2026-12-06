"""ჩატის ქვეშ: „ჩქარას“ (საჭმელი, ყავა) და Crypto Shop-ის შეთავაზებები ღილაკებით და შეკვეთის ფანჯარა.

შეკვეთა მხოლოდ ღილაკით „ვადასტურებ“ იქმნება (მომხმარებლის დასტური), არა ჩატის ტექსტით.
ბარათის ველები ფანჯრის დახურვისას ქრება და მხოლოდ მაღაზიას იგზავნება. ლოგიკა: ui/service_shops.py.
სტილი: styles/cards.css (.st-key-service_offers).
"""
import httpx
import streamlit as st

from ui import addresses, devnet_wallets, service_shops
from ui.service_shops import ServiceShopError

CHQARA_TEST_CARD = "სატესტო ბარათი: 4111 1111 1111 1111 (ვადა მომავალი, CVC ნებისმიერი); 4000 0000 0000 0002 უარყოფილია."
CRYPTO_TEST_CARD = "სატესტო ბარათი: 4242 4242 4242 4242; ბოლოს 0002 = უარყოფილი."


def _gel(minor: int) -> str:
    lari, tetri = divmod(int(minor), 100)
    return f"{lari}.{tetri:02d} ₾" if tetri else f"{lari} ₾"


def _done(text: str) -> None:
    """შედეგი ჩატში, როგორც ასისტენტის პასუხი, და გვერდის განახლება."""
    from ui.state import persist

    ss = st.session_state
    ss.chat.append(("assistant", text))
    ss.pop("service_offers", None)
    persist()
    st.rerun()


@st.dialog("შეკვეთა · ჩქარა", width="medium")
def chqara_checkout(offer: dict) -> None:
    from ui.state import require_user

    user = require_user()
    st.markdown(f"**{offer['emoji']} {offer['name']}** · {offer['venue']} · {_gel(offer['price_minor'])}")
    token = st.context.cookies.get(service_shops.CHQARA_COOKIE)
    account = service_shops.chqara_account(token)
    if account is None:
        st.info("შეკვეთა თქვენი „ჩქარას“ ანგარიშით იქმნება. ჯერ შედით „ჩქარაში“, შემდეგ დაბრუნდით და ისევ დააჭირეთ „შეკვეთას“.")
        st.link_button("„ჩქარაში“ შესვლა", service_shops.public_url("chqara") + "/", icon=":material/open_in_new:")
        return
    try:
        districts = service_shops.chqara_districts()
    except (httpx.HTTPError, ValueError, KeyError):
        st.error("„ჩქარა“ არ პასუხობს. სცადეთ ცოტა ხანში.")
        return
    quantity = st.number_input("რაოდენობა", 1, 20, 1)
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
        _done(f"✅ „ჩქარაში“ შეკვეთა მიღებულია: **{done['number']}**\n\n"
              f"- {offer['name']} × {int(quantity)} · {done['venue']['name']}\n"
              f"- სულ {_gel(done['total_minor'])} (მიტანა {_gel(done['delivery_fee_minor'])}) · {paid}\n"
              f"- მიტანა ~{done['eta_minutes']} წთ · {city.strip()}, {street.strip()} {house.strip()}\n\n"
              f"[სტატუსის ნახვა „ჩქარაში“]({service_shops.public_url('chqara')}/)")


@st.dialog("ყიდვა · Crypto Shop", width="medium")
def crypto_checkout(coin: dict, limits: dict) -> None:
    from ui.state import require_user

    st.markdown(f"**{coin['symbol']}** · {coin['name']} · 1 {coin['symbol']} ≈ {coin['gel']:,.2f} ₾")
    low, high = float(limits.get("min_gel") or 5), float(limits.get("max_gel") or 5000)
    gel = st.number_input("თანხა ლარებში", low, high, max(low, 20.0), step=5.0)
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
        _done(f"✅ Crypto Shop: ნაყიდია **{r['amount']} {r['symbol']}** ({gel:,.2f} ₾, საკომისიო {r['fee_gel']:.2f} ₾).\n\n"
              f"{where}." + (f"\n\n{r['note']}" if r.get("note") else ""))


def service_offers(kind: str, user_text: str, message_index: int) -> None:
    """ჩატის ბოლო პასუხის ქვეშ: შეთავაზების ბარათები ღილაკით „შეკვეთა“ / „ყიდვა“."""
    ss = st.session_state
    cache = ss.get("service_offers")
    if not cache or cache[0] != (kind, message_index):
        try:
            data = (service_shops.chqara_offers(user_text), {}) if kind == "chqara" \
                else service_shops.crypto_offers(user_text)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            data = ([], {})
        cache = ss["service_offers"] = ((kind, message_index), data)
    offers, limits = cache[1]
    if not offers:
        return
    with st.container(key="service_offers"):
        st.caption("შეკვეთა აქედანვე" if kind == "chqara" else "ყიდვა აქედანვე")
        columns = st.columns(min(len(offers), 3))
        for i, offer in enumerate(offers):
            with columns[i % len(columns)].container(border=True):
                if kind == "chqara":
                    st.markdown(f"**{offer['emoji']} {offer['name']}**")
                    st.caption(f"{offer['venue']} · {_gel(offer['price_minor'])} + მიტანა 15%")
                    if st.button("შეკვეთა", key=f"svc_chqara_{offer['venue_id']}_{offer['item_id']}",
                                 type="primary", width="stretch"):
                        chqara_checkout(offer)
                else:
                    st.markdown(f"**{offer['symbol']}** · {offer['name']}")
                    st.caption(f"{offer['gel']:,.2f} ₾")
                    if st.button("ყიდვა", key=f"svc_crypto_{offer['symbol']}", type="primary", width="stretch"):
                        crypto_checkout(offer, limits)
