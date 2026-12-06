"""მოქმედების ბარათები ჩატის ქვეშ: ნაპოვნი მაღაზია, შენახული მისამართი, მიზნის, ბარათის და გადახდის დასტური,
გადახდილია, Firewall-ის შეჯამება და მისამართის შეცვლა.

ადამიანის ყველა დასტური აქ ხდება ღილაკებით. LLM-ს ამის tool არ აქვს. სტილი: styles/cards.css.
agent=None: შენახული საუბარი ისტორიიდან, ღილაკების გარეშე.
"""
import streamlit as st

from agent.loop import Session, ShoppingAgent
from common.merchants import order_endpoint, personal_devnet_wallet_required, ready_demo_payer
from ui import payment_methods, stores
from ui.components.address import address_card, can_change, change_panel
from ui.components.card_form import card_form
from ui.components.checkout_details import checkout_details
from ui.components.icons import icon
from ui.components.store_link import connection_card
from ui.format import day, deadline, gel, payment_method, store
from ui.markup import address_html, esc, kv, md, money
from ui.state import act, last_cart, require_user

REFUND_TEXT = "მინდა ამ შეკვეთის თანხის დაბრუნების მოთხოვნა."


def title(icon_name: str, text: str) -> None:
    md(f'<div class="ag-title">{icon(icon_name)}<span>{esc(text)}</span></div>')


def _item_text(item: dict) -> str:
    size = item.get("attributes", {}).get("size") or item.get("size")
    qty = f" × {item['quantity']}" if item.get("quantity", 1) > 1 else ""
    return esc(item["title_ka"]) + (f", ზომა {esc(size)}" if size else "") + qty


def cart_rows(cart: dict) -> list[tuple[str, str]]:
    """კალათის ხაზები: ყველა ნივთი, აქციის ფასდაკლება (მაღაზიის quote-იდან), მაღაზია, მიწოდება, მისამართი."""
    items = cart["items"]
    rows = [("ნივთი" if len(items) == 1 else f"ნივთი {n}", _item_text(item)) for n, item in enumerate(items, 1)]
    rows += [("ფასდაკლება", f'{esc(d["title_ka"])} · <b class="ag-num">−{gel(d["amount"])}</b>')
             for d in cart.get("discounts") or []]
    return rows + [("მაღაზია", esc(cart["merchant"]["name_ka"])),
            ("მიწოდება", esc(day(cart["shipping"]["delivery_eta"]))),
            ("მისამართი", address_html(cart["shipping"].get("address")))]


def store_card(agent, p: dict) -> None:
    """აგენტმა იპოვა მაღაზია, რომელიც მომხმარებელს სანდოებში არ აქვს. დამატებას მხოლოდ ეს ღილაკი წყვეტს."""
    rows = [("მაღაზია", f"<b>{esc(p['name_ka'])}</b>"), ("საიტი", f"<code>{esc(p.get('website') or '—')}</code>")]
    if p.get("reason_ka"):
        rows.append(("რატომ", esc(p["reason_ka"])))
    with st.container(key="card_store"):
        title("store", "ვიპოვე კიდევ ერთი მაღაზია")
        kv(rows)
        st.caption("ხომ არ განიხილავთ ამ მაღაზიაში ყიდვასაც? დამატების შემდეგ აგენტი მასშიც მოძებნის. "
                   "სიის შეცვლა ნებისმიერ დროს შეგიძლიათ გვერდზე „მაღაზიები“.")
        a, b, _ = st.columns([2.3, 1.7, 1])
        if a.button("დამატება სანდოებში", type="primary", key="store_yes", width="stretch"):
            stores.set_trusted(require_user().id, p["merchant_id"], True)
            act(agent.decide_store, True)
        if b.button("არა, მადლობა", key="store_no", width="stretch"):
            act(agent.decide_store, False)


def bundle_card(agent, p: dict) -> None:
    """აქციის ნაკრები: აგენტი თავისით არაფერს ამატებს, მეორე ნივთს მხოლოდ ეს ღილაკი წყვეტს."""
    q = p["quote"]
    rows = [("აქცია", f"<b>{esc(p['title_ka'])}</b>")]
    rows += [("დაემატება", _item_text(i)) for i in p.get("extra_items", [])]
    rows += [("მხოლოდ მთავარი ნივთი", money(p["single_total"])),
             ("ნაკრების ჯამი", money(q["total"], bold=True)),
             ("ნაკრების ფასდაკლება", money(p["saved"]))]
    extra_minor = q["total"]["amount_minor"] - p["single_total"]["amount_minor"]
    if extra_minor:
        label = "ნაკრები ერთი ნივთის ნაცვლად ძვირია" if extra_minor > 0 else "ნაკრები ერთი ნივთის ნაცვლად იაფია"
        rows.append((label, money({"amount_minor": abs(extra_minor), "currency": q["total"]["currency"]})))
    with st.container(key="card_bundle"):
        title("tag", "ნაკრები ფასდაკლებით")
        kv(rows)
        st.caption("ფასდაკლება მაღაზიის ოფიციალური შეთავაზებიდანაა. თუ დაეთანხმებით, მიზანი განახლდება "
                   "(მეტი ნივთი და ახალი ბიუჯეტი) და ახალ მიზანს ბარათზე დაადასტურებთ.")
        a, b, _ = st.columns([2, 2, 1])
        if a.button("დიახ, ნაკრები", type="primary", key="bundle_yes", width="stretch"):
            act(agent.decide_bundle, True)
        if b.button("არა, მხოლოდ ერთი", key="bundle_no", width="stretch"):
            act(agent.decide_bundle, False)


def intent_card(agent, intent: dict, preview: dict | None = None) -> None:
    c = intent["constraints"]
    hints = c.get("item_hints", {})
    what = esc(hints.get("query_ka", "—")) + (f", ზომა {esc(hints['size'])}" if hints.get("size") else "")
    pct = intent.get("hitl_policy", {}).get("over_budget_ask_up_to_pct", 0)
    rows = [("რა", what), ("ბიუჯეტი", f"{money(c['max_total'], bold=True)} მიწოდების ჩათვლით"),
            ("რაოდენობა", f"მაქსიმუმ {c.get('max_items', 1)} ცალი"),
            ("მაღაზიები", esc(", ".join(store(m) for m in c["allowed_merchants"]))),
            ("მიწოდების ვადა", esc(deadline(c.get("deliver_by")))),
            ("მისამართი", address_html(intent.get("ship_to"))),
            ("გადახდა", esc(payment_method(c.get("payment_method"))))]
    if preview:
        total, delivery = preview["total"], preview["shipping"]
        rows[1:2] = [("ნივთები", gel(total["amount_minor"] - delivery["amount_minor"])),
                     ("მიტანა", gel(delivery)), ("ჯამი", money(total, bold=True))]
        if c["max_total"]["amount_minor"] < total["amount_minor"]:
            rows.insert(4, ("თქვენი მითითებული ლიმიტი", money(c["max_total"])))
    if hints.get("product_sku"):
        rows.insert(1, ("არჩეული ნივთი", f"{esc(hints.get('product_name_ka', ''))} · {esc(hints['product_sku'])}"))
    if hints.get("color_preference_ka"):
        rows.insert(2, ("ფერის არჩევანი", esc(hints["color_preference_ka"])))
    if hints.get("verified_details_ka"):
        rows.insert(2, ("შემოწმებული დეტალები", esc(hints["verified_details_ka"])))
    if c.get("payment_method") == "card_prepaid":
        linked = payment_methods.default_for_user(require_user().id)
        card_label = f"{linked.label} · დემო" if linked else "სატესტო ბარათს გადახდისას აირჩევთ"
        rows.append(("ბარათი", esc(card_label)))
    funding = intent.get("funding", {})
    if funding.get("mode") == "preauth_hold":
        hold = (f"{money(funding.get('hold_amount'), bold=True)} "
                '<span class="ag-muted">· ჩამოიჭრება მხოლოდ ზუსტი ფასი</span>')
        rows.append(("ბარათზე დაიბლოკება", hold))
    elif funding.get("mode") == "on_delivery":
        rows.append(("ბარათზე დაიბლოკება", '<span class="ag-muted">არაფერი · თანხას კურიერი მიიღებს</span>'))
    elif c.get("payment_method") == "solana_devnet":
        rows.append(("ქსელი", "Solana Devnet · მხოლოდ საცდელი SOL"))
    elif funding.get("mode") == "merchant_checkout":
        rows.append(("ბარათზე დაიბლოკება", ('<span class="ag-muted">არაფერი · ბარათს გადახდისას შეიყვანთ, '
                                            'თანხას მაღაზიის ბანკი ჩამოჭრის</span>')))
    with st.container(key="card_intent"):
        title("shield-check", "გადაამოწმეთ შეკვეთა" if preview else "დაადასტურეთ მიზანი და მისამართი")
        md(f'<div class="ag-quote">„{esc(intent["natural_language_ka"])}“</div>')
        kv(rows)
        if pct:
            st.caption(f"თუ საუკეთესო ვარიანტი ბიუჯეტს {pct}%-მდე აჭარბებს, აგენტი ჯერ გკითხავთ. "
                       "ამ ფარგლებს გარეთ ვერაფერს იყიდის, მისამართს კი დასტურის შემდეგ ვეღარ შეცვლის.")
        a, b, _ = st.columns([1.3, 1, 2.6])
        if a.button("ვადასტურებ", type="primary", key="intent_yes", width="stretch"):
            act(agent.approve_intent, True)
        if b.button("არა", key="intent_no", width="stretch"):
            act(agent.approve_intent, False)


def funding_card(agent, hold: dict) -> None:
    with st.container(key="card_funding"):
        title("card", "დაადასტურეთ ბარათი ბანკის გვერდზე")
        md(f'<div class="ag-amount">{gel(hold.get("amount"))}</div>'
           '<div class="ag-muted">დაიბლოკება ბარათზე. აგენტი ბარათის მონაცემებს ვერ ხედავს.</div>')
        a, b, _ = st.columns([1.6, 1.6, 1.8])
        if hold.get("approval_url"):
            a.link_button("ბანკის გვერდის გახსნა", hold["approval_url"], type="primary", width="stretch")
        if b.button("დავადასტურე", key="funding_done", width="stretch"):
            act(agent.funding_done, True)


def payment_card(agent, s: Session, payment: dict) -> None:
    prompt = payment.get("human_prompt") or {}
    decision = payment.get("decision") or {}
    amount = payment.get("amount")
    cart = s.carts.get(payment.get("cart_id", "")) or last_cart(s)
    rows = cart_rows(cart) if cart else []
    old = s.carts.get(cart.get("replaces_cart_id") or "") if cart else None
    if cart and old and old.get("total") != cart.get("total"):  # ფასი შეიცვალა: ძველი ჯამი ძველ კალათაშია
        rows.insert(0, ("ფასი შეიცვალა", f'{money(old["total"])} → <b class="ag-num">{gel(cart["total"])}</b>'))
    if s.intent and amount:
        limit = s.intent["constraints"]["max_total"]["amount_minor"]
        over = amount["amount_minor"] - limit
        if over > 0:
            rows.append(("ბიუჯეტი", f'{money(limit)} · <b class="ag-num">+{gel(over)} ({over * 100 / limit:.0f}%)</b>'))
        if s.intent["constraints"].get("payment_method") == "card_prepaid":
            linked = payment_methods.default_for_user(require_user().id)
            card_label = f"{linked.label} · დემო" if linked else "სატესტო ბარათს შემდეგ ეტაპზე აირჩევთ"
            rows.append(("ბარათი", esc(card_label)))
    with st.container(key="card_payment"):
        title("wallet", prompt.get("title_ka") or "დაადასტურეთ გადახდა?")
        md(f'<div class="ag-amount">{gel(amount)}</div>')
        if rows:
            kv(rows)
        elif prompt.get("body_ka"):
            st.write(prompt["body_ka"])
        if decision.get("explanation_ka"):
            st.caption(f"Firewall: {decision['explanation_ka']}")
        a, b, _ = st.columns([1.5, 1.3, 2.2])
        if a.button(f"გადახდა {gel(amount)}", type="primary", key="pay_yes", width="stretch"):
            act(agent.decide_payment, True)
        if b.button("უარყოფა", key="pay_no", width="stretch"):
            act(agent.decide_payment, False)


def repeat_confirmation_card(agent, pending: dict) -> None:
    """Show the current quote before any receipt-initiated purchase."""
    key = f"repeat_confirm_{pending['quote_id']}"
    with st.container(key=key, border=True):
        title("store", "განმეორებითი შეკვეთა")
        kv([("ნივთი", esc(pending["title"])), ("რაოდენობა", esc(str(pending["quantity"]))),
            ("მიწოდება", money(pending["shipping"])), ("საბოლოო ჯამი", money(pending["total"], bold=True))])
        yes, no, _ = st.columns([1.5, 1, 2.5])
        if yes.button("კი, ვიყიდო", key=f"{key}_yes", type="primary", width="stretch"):
            act(agent.confirm_repeat_purchase, True, pending["quote_id"])
        if no.button("არა", key=f"{key}_no", width="stretch"):
            act(agent.confirm_repeat_purchase, False, pending["quote_id"])


def done_card(agent, s: Session, receipt: dict, *, key: str, repeat_agent=None) -> None:
    p = receipt["payment"]
    cart = receipt["cart"]
    rows = (cart_rows(cart) if cart else []) + [("შეკვეთა", f"<code>{esc(p.get('order_id'))}</code>")]
    on_delivery = p.get("status") == "pay_on_delivery"
    method = receipt["method"]
    if on_delivery:
        rows.append(("გადახდა", esc(payment_method(method))))
    refunded = p.get("refunded_total")
    if refunded:
        rows.append(("დაბრუნდა", f"<b>{gel(refunded)}</b>"))
    chain = (p.get("provider") or {}).get("chain") or {}
    if chain.get("explorer_url"):  # PAYMENT_MODE=solana: on-chain მტკიცებულება
        rows.append(("Solana devnet", f'<a href="{esc(chain["explorer_url"])}" target="_blank">'
                                      f'tx {esc(chain["signature"][:10])}…</a>'))
        for r in chain.get("refunds") or []:
            rows.append(("დაბრუნება (devnet)", f'<a href="{esc(r["explorer_url"])}" target="_blank">'
                                               f'tx {esc(r["signature"][:10])}…</a>'))
    status = p.get("status")
    with st.container(key=key):
        heading = ("შეკვეთილია, გადახდა კურიერთან" if on_delivery
                   else "შეკვეთა გაუქმდა" if status == "cancelled"
                   else "თანხა დაბრუნდა" if status == "refunded"
                   else "დაბრუნება მოთხოვნილია" if status == "refund_requested" else "გადახდილია")
        title("check", heading)
        md(f'<div class="ag-amount">{gel(p.get("amount"))}</div>')
        kv(rows)
        mid = ((cart or {}).get("merchant") or {}).get("id")
        order_id = p.get("order_id")
        prepare_repeat = getattr(repeat_agent, "prepare_repeat_from_receipt", None)
        if status in {"captured", "pay_on_delivery"} and callable(prepare_repeat):
            if st.button("იგივე კიდევ ვიყიდო", key=f"{key}_repeat"):
                act(prepare_repeat, receipt["key"])
        if agent is not None and mid and status in {"captured", "pay_on_delivery", "partially_refunded"}:
            if order_endpoint(mid, "invoice_path", order_id) and not (
                    s.invoice_html and s.invoice_order_id == order_id):
                if st.button("ინვოისის მომზადება", key="prepare_invoice"):
                    act(agent.prepare_invoice)
            if order_endpoint(mid, "order_path", order_id):
                if st.button("გაუქმების და დაბრუნების პირობები", key="order_options"):
                    act(agent.check_order_actions)
                options = s.order_actions
                if options and options.get("order_id") == order_id:
                    if options.get("can_cancel"):
                        st.caption("მაღაზია ახლა გაუქმებას უშვებს. გაუქმებამდე კიდევ ერთხელ დაადასტურეთ.")
                        k = f"confirm_cancel_{order_id}"
                        if st.checkbox("მინდა ამ შეკვეთის გაუქმება", key=k):
                            if st.button("დაადასტურეთ გაუქმება", key=f"cancel_order_{order_id}"):
                                act(agent.cancel_current_order)
                    elif options.get("can_request_refund"):
                        st.caption("გაუქმება აღარ შეიძლება. მაღაზია დაბრუნების მოთხოვნას იღებს.")
                    else:
                        st.caption("ამ ეტაპზე მაღაზია არც გაუქმებას და არც დაბრუნებას არ ადასტურებს.")
        if agent is not None and s.invoice_html and p.get("order_id") and s.invoice_order_id == p["order_id"]:
            st.download_button("ინვოისის ჩამოტვირთვა", data=s.invoice_html.encode("utf-8"),
                               file_name=f"agent-guard-order-{p['order_id']}-invoice.html",
                               mime="text/html", key=f"download_invoice_{p['order_id']}",
                               icon=":material/download:")
            st.caption("ინვოისი შეიცავს პირად მონაცემებს; ჩამოტვირთეთ მხოლოდ თქვენს მოწყობილობაზე.")
        if on_delivery:
            st.caption("ბარათიდან არაფერი ჩამოჭრილა. თანხას კურიერი მიიღებს მიწოდებისას. "
                       "მაღაზია მიმღებს მიწოდებამდე დაუკავშირდება.")
        elif status == "captured":
            st.caption("ბარათიდან ჩამოიჭრა მხოლოდ ეს თანხა, დაბლოკილის დანარჩენი ნაწილი თავისუფლდება. "
                       "მაღაზია მიმღებს მიწოდებამდე დაუკავშირდება.")
            if agent is not None and st.button("თანხის დაბრუნების მოთხოვნა", key="refund_ask"):
                act(agent.send, REFUND_TEXT, user_text=REFUND_TEXT)
        elif status == "cancelled":
            st.caption("მაღაზიამ შეკვეთის გაუქმება დაადასტურა.")
        elif status == "refund_requested":
            st.caption("Firewall-მა შეამოწმა თანხა, მოთხოვნა მაღაზიას გაეგზავნა. მაღაზია განიხილავს და, "
                       "თანხმობისას, ბარათზე დააბრუნებს. სტატუსი მაღაზიის საიტზე, „ჩემს შეკვეთებშიც“ ჩანს.")
        else:
            st.caption("Firewall-მა შეამოწმა, რომ დასაბრუნებელი თანხა გადახდილს არ აჭარბებს. "
                       "ბარათზე ბანკის წესით ბრუნდება.")


def firewall_alerts(s: Session) -> None:
    blocked = {}
    for event in s.events:
        if event.get("kind") == "firewall_blocked":
            key = (event.get("merchant_id", ""), event.get("sku", ""))
            blocked[key] = event
    if not blocked:
        return

    with st.container(key="firewall_summary"):
        with st.expander(f"Firewall-მა დაბლოკა {len(blocked)} პროდუქტი",
                         expanded=False, icon=":material/shield:"):
            st.caption("ეს პროდუქტები ძებნიდან გამოირიცხა. ისინი კალათაში ვერ მოხვდება.")
            for i, (key, event) in enumerate(reversed(blocked.items())):
                if i:
                    st.divider()
                product = s.products.get(key, {})
                why = event.get("explanation_ka") or "პროდუქტის ტექსტში საეჭვო მითითებაა."
                kv([("პროდუქტი", f"<b>{esc(product.get('title_ka') or key[1])}</b>"),
                    ("მაღაზია", esc(store(key[0]))), ("მიზეზი", esc(why))])
                evidence = [f["evidence"] for f in event.get("findings", []) if f.get("evidence")]
                if evidence:
                    st.caption("რა ეწერა პროდუქტის ტექსტში")
                    for ev in evidence:
                        st.code(ev, language=None, wrap_lines=True)


def revised_budget_card(agent, s: Session, offer: dict) -> None:
    """Require a click on the exact disclosed amount, not a second checkout form."""
    cart_id = offer["cart_id"]
    cart = s.carts.get(cart_id) or {}
    items = cart.get("items") or []
    limit = ((s.intent or {}).get("constraints") or {}).get("max_total")
    with st.container(key="card_budget_confirmation", border=True):
        title("wallet", "შეკვეთის ახალი ჯამი")
        rows = [("ნივთი", _item_text(items[0]))] if items else []
        rows += [("მიტანა", gel((cart.get("shipping") or {}).get("amount"))),
                 ("თქვენი ლიმიტი", gel(limit)), ("საბოლოო ჯამი", money(cart["total"], bold=True))]
        kv(rows)
        st.caption("ჯერ არაფერი გადახდილა.")
        approve, decline = st.columns(2)
        if approve.button(f"ვეთანხმები {gel(offer['total'])}", key=f"budget_yes_{cart_id}", type="primary",
                          width="stretch"):
            act(agent.confirm_budget_choice, offer, True, user_text=f"ვეთანხმები {gel(offer['total'])}")
        if decline.button("არა", key=f"budget_no_{cart_id}", width="stretch"):
            act(agent.confirm_budget_choice, offer, False, user_text="არა")


def action_cards(agent, s: Session, *, show_catalog: bool = True) -> None:
    """ჩატის ქვეშ მხოლოდ გადახდის შედეგი და ის, რასაც ახლა თქვენი დასტური სჭირდება."""
    p = s.pending
    get_methods = getattr(agent, "checkout_method_options", None)
    change_method = getattr(agent, "change_checkout_method", None)
    methods = get_methods(s) if callable(get_methods) and callable(change_method) else []
    if "solana_devnet" in methods and "card_prepaid" in methods:
        intent = s.require_intent()
        current = intent["constraints"].get("payment_method")
        with st.container(key="checkout_method_choices", border=True):
            st.caption("გადახდის მეთოდი · " + payment_method(current))
            cols = st.columns(len(methods))
            for col, method in zip(cols, methods):
                if col.button(payment_method(method), disabled=(current == method),
                              key=f"switch_rail_{method}_{intent['id']}", width="stretch"):
                    act(change_method, method, intent["id"])
    if show_catalog and agent is not None and not p and not s.recommendations:
        for mid, sku in s.quick_offer_keys:
            product = s.products.get((mid, sku), {})
            if st.button(f"არჩევა: {product.get('title_ka', sku)}", key=f"choose_offer_{mid}_{sku}",
                         icon=":material/arrow_forward:"):
                act(agent.select_quick_offer, mid, sku)
    if not p or agent is None:
        if agent is not None and can_change(s):
            change_panel(agent, s)
        return
    if p["kind"] in {"checkout_details", "store_connection", "card", "solana_quote", "solana_pay"} and s.selected_offer:
        mid, sku = s.selected_offer
        if p.get("merchant_id", mid) == mid and p.get("sku", sku) == sku:
            product = s.products.get((mid, sku), {})
            photo = ShoppingAgent._catalog_photo(mid, product.get("images"))
            if photo:
                st.image(photo, caption=product.get("title_ka", ""), width=150)
            else:
                st.caption("მაღაზიას ამ ნივთის ფოტო არ აქვს მოწოდებული.")
    if p["kind"] == "store_connection":
        connection_card(agent, p)
    elif p["kind"] == "store":
        store_card(agent, p)
    elif p["kind"] == "address":
        address_card(agent, p)
    elif p["kind"] == "checkout_details":
        checkout_details(agent, p)
    elif p["kind"] == "service_order":  # „ჩქარა“ / Crypto Shop
        from ui.components.service_shop import service_order_card
        service_order_card(agent, p)
    elif p["kind"] == "solana_quote":
        with st.container(border=True):
            title("wallet", "საცდელი Solana გადახდის დასტური")
            st.text(f"{p['title']} · {p['quantity']} ცალი")
            st.markdown(f"მიტანა: {gel(p['shipping'])} · **ჯამი: {gel(p['total'])}**")
            wallet = getattr(agent, "linked_devnet_wallet", lambda _: None)(s)
            demo = ready_demo_payer() and not wallet
            st.caption("გამზადებული დემოს საფულე · მხოლოდ Devnet, რეალური SOL არ იხარჯება."
                       if demo else "გადარიცხვა სატესტო ქსელზეა (Devnet).")
            yes, no = st.columns(2)
            with yes:
                if personal_devnet_wallet_required() and not (wallet or demo):
                    st.page_link("pages/payment_methods.py", label="Devnet საფულის მიბმა", icon=":material/account_balance_wallet:")
                elif st.button("გადახდის მომზადება" if wallet else "დემოს საფულით გადახდა" if demo else "კი, გადავიხადო",
                               key=f"solana_yes_{p['quote_id']}", type="primary"):
                    act(agent.confirm_devnet_quote, True, p["quote_id"])
            with no:
                if st.button("არა", key=f"solana_no_{p['quote_id']}"):
                    act(agent.confirm_devnet_quote, False, p["quote_id"])
    elif p["kind"] == "solana_wallet_proof":
        chain = p["payment"]["provider"]["chain"]
        whole, fraction = divmod(chain["lamports"], 1_000_000_000)
        amount = f"{whole}.{fraction:09d}".rstrip("0").rstrip(".")
        with st.container(border=True):
            title("wallet", "გადახდა შენი საფულით · მხოლოდ Devnet")
            st.caption("საფულეში აირჩიეთ Devnet. გადაიტანეთ თანხა ზუსტად და დაურთეთ შეკვეთის memo. რეალური SOL არ გამოიყენოთ.")
            st.markdown(f"**{amount} საცდელი SOL**")
            st.caption("მაღაზიის საჯარო მისამართი")
            st.code(chain["wallet"])
            st.caption("შეკვეთის memo")
            st.code(chain["memo"])
            st.caption(f"მიბმული გამგზავნი: {chain['payer'][:5]}…{chain['payer'][-5:]}")
            with st.form(key=f"wallet_proof_{p['payment']['payment_id']}", clear_on_submit=False):
                signature = st.text_input("ტრანზაქციის ხელმოწერა (signature)", max_chars=100)
                if st.form_submit_button("გადახდის შემოწმება", type="primary"):
                    act(agent.submit_wallet_proof, signature)
    elif p["kind"] == "solana_verify":
        payment = p["payment"]
        proof = (payment.get("provider") or {}).get("chain") or {}
        title("wallet", "Devnet: მაღაზიის დასტურის მოლოდინში")
        st.caption("ახალი გადარიცხვა არ იგზავნება. გადაამოწმეთ იმავე ტრანზაქციის სტატუსი.")
        if proof.get("explorer_url"):
            st.link_button("Solana Explorer (Devnet)", proof["explorer_url"])
        if st.button("მაღაზიაში სტატუსის შემოწმება", key="solana_recheck", type="primary"):
            act(agent.verify_devnet_payment)
    elif p["kind"] == "budget_confirm":
        if callable(getattr(agent, "confirm_budget_choice", None)):
            revised_budget_card(agent, s, p)
    elif p["kind"] == "repeat_confirm":
        repeat_confirmation_card(agent, p)
    elif p["kind"] == "intent":
        intent_card(agent, p["intent"], p.get("checkout_preview"))
    elif p["kind"] == "funding":
        funding_card(agent, p["hold"])
    elif p["kind"] == "payment":
        payment_card(agent, s, p["payment"])
    elif p["kind"] == "bundle":
        bundle_card(agent, p)
    elif p["kind"] == "card":
        card_form(agent, p)
    if p["kind"] not in {"budget_confirm", "repeat_confirm", "solana_quote", "solana_wallet_proof", "solana_verify"} and can_change(s):  # დასტურის ბარათის ქვეშ: „მისამართის შეცვლა"
        change_panel(agent, s)
