"""Conversational reorder, exact receipt approval, price/stock and duplicate protection."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace

import pytest

from tests.test_repeat_order import repeat, request


@pytest.fixture
def catalog(repeat):
    agent, guard, s, _, product, _ = repeat
    s.payment["payment_id"] = "payment_first"
    source_call = agent.merchants.call
    captured = {"price": 3500, "available_qty": 99, "quote_count": 0}

    async def call(mid, name, args):
        result = deepcopy(await source_call(mid, name, args))
        if name == "get_product":
            return result
        captured["quote_count"] += 1
        qty = min(captured["available_qty"], args["items"][0]["quantity"])
        price = {"amount_minor": captured["price"], "currency": "GEL"}
        result["quote_id"] = f"quote_{captured['quote_count']}"
        result["items"][0].update(quantity=qty, unit_price=price)
        result["total"] = {"amount_minor": 500 + qty * captured["price"], "currency": "GEL"}
        captured["quote"] = result
        return result

    def sign(intent_id, merchant_id, quote_id, _replacement=None):
        q = captured["quote"]
        assert merchant_id == "store_main" and quote_id == q["quote_id"]
        intent = s.intent
        assert intent_id == intent["id"]
        return {"status": "signed", "cart_id": "fresh_cart", "cart": {
            **q, "id": "fresh_cart", "intent_id": intent_id,
            "merchant": {"id": merchant_id, "name_ka": "ყველაფერი"},
            "shipping": {**q["shipping"], "address": intent["ship_to"], "delivery_eta": q["delivery_eta"]},
        }}

    def pay(cart_id, _checkout):
        cart = s.carts[cart_id]
        return {**s.payment, "payment_id": "payment_new", "order_id": "№1002",
                "cart_id": cart_id, "amount": cart["total"]}

    agent.merchants.call = call
    guard.create_cart.side_effect = sign
    guard.pay.side_effect = pay
    return agent, guard, s, captured, product


def test_three_means_three_new_units_and_quote_bound_confirmation(catalog):
    a, g, s, data, _ = catalog
    reply = request(a, s, "სამი ცალი იგივე თერმოსი მიყიდე")
    assert "3 ცალი" in reply and "110 ₾" in reply
    q = s.pending["quote_id"]
    assert s.pending["quantity"] == 3 and s.pending["total"]["amount_minor"] == 11000
    g.pay.assert_not_called()
    assert "№1002" in asyncio.run(a.confirm_repeat_purchase(s, True, q))
    assert g.propose_intent.call_args.args[0]["constraints"]["max_items"] == 3
    assert s.payment["amount"]["amount_minor"] == 11000
    assert "აღარ არის აქტიური" in asyncio.run(a.confirm_repeat_purchase(s, True, q))
    g.pay.assert_called_once()


def test_three_in_total_subtracts_verified_prior_quantity(catalog):
    a, g, s, *_ = catalog
    request(a, s, "სულ სამი მინდა, ერთი უკვე ვიყიდე")
    assert s.pending["quantity"] == 2
    assert s.pending["total"]["amount_minor"] == 7500
    g.pay.assert_not_called()


def test_price_question_is_not_purchase(catalog):
    a, g, s, *_ = catalog
    assert "110 ₾" in request(a, s, "სამი რომ ვიყიდო, რა დაჯდება?")
    assert s.pending is None
    g.propose_intent.assert_not_called()
    g.pay.assert_not_called()


@pytest.mark.parametrize("limit,paid", [(20, False), (50, True)])
def test_direct_purchase_under_explicit_delivered_cap(catalog, limit, paid):
    a, g, s, *_ = catalog
    reply = request(a, s, f"იგივე იყიდე, თუ მიტანიანად {limit} ₾-ში ეტევა")
    if paid:
        assert "№1002" in reply
        g.pay.assert_called_once()
    else:
        assert "ლიმიტს აჭარბებს" in reply
        g.pay.assert_not_called()
    assert s.pending is None


def test_not_authorized_to_buy_under_extra_unsupported_condition(catalog):
    a, g, s, *_ = catalog
    request(a, s, "იგივე იყიდე, თუ მიტანიანად 50 ₾-ში ეტევა და შეფუთვა საჩუქარია")
    assert s.pending is None  # do not discard the extra constraint and offer a looser order
    g.pay.assert_not_called()


def test_price_change_after_click_and_short_stock_do_not_pay(catalog):
    a, g, s, data, _ = catalog
    asyncio.run(a.prepare_repeat_from_receipt(s, "payment_id:payment_first"))
    q = s.pending["quote_id"]
    data["price"] = 3600
    assert "შეიცვალა" in asyncio.run(a.confirm_repeat_purchase(s, True, q))
    g.pay.assert_not_called()
    data["available_qty"] = 2
    assert "3 ცალი" in request(a, s, "სამი ცალი იგივე თერმოსი მიყიდე")
    assert s.pending is None
    g.pay.assert_not_called()


def test_reject_text_or_button_does_not_pay(catalog):
    a, g, s, *_ = catalog
    assert "არ გავიმეორებ" in request(a, s, "იგივე აღარ მიყიდო")
    asyncio.run(a.prepare_repeat_from_receipt(s, "payment_id:payment_first"))
    assert "გაუქმდა" in request(a, s, "არა")
    g.pay.assert_not_called()


def test_model_can_interpret_language_but_cannot_submit_payment(catalog):
    a, g, s, *_ = catalog
    seen = []

    def llm(_instructions, messages, tools):
        assert [t["name"] for t in tools] == ["interpret_repeat"]
        assert "555000012" not in str(messages) and "test-session" not in str(messages)
        seen.append(messages)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="interpret_repeat",
                                                           input={"action": "buy", "quantity": 4, "receipt": 1})])

    a.llm = llm
    assert "4 ცალი" in request(a, s, "როგორც წინა ჯერზე ოღონდ ოთხეული")
    assert seen and s.pending["quantity"] == 4
    g.pay.assert_not_called()


def test_ambiguous_title_requires_receipt_selection(catalog):
    a, g, s, *_ = catalog
    older = deepcopy(s.carts["old_cart"])
    older["id"] = "second_cart"
    older["items"][0].update(sku="MS-8", title_ka="დიდი თერმოსი")
    s.carts["second_cart"] = older
    s.receipts.append({"payment": {**s.payment, "cart_id": "second_cart", "payment_id": "payment_older"}})
    assert "რომელი" in request(a, s, "ის თერმოსი მიყიდე")
    g.pay.assert_not_called()


def test_historical_receipt_fetches_only_the_matching_signed_order(catalog):
    a, g, s, _, _ = catalog
    historical_cart = deepcopy(s.carts["old_cart"])
    historical_cart.update(id="older_cart", intent_id="older_intent")
    s.carts["older_cart"] = historical_cart
    historical_intent = deepcopy(s.intent)
    historical_intent["id"] = "older_intent"
    historical_payment = {**s.payment, "cart_id": "older_cart", "payment_id": "payment_older", "order_id": "№999"}
    s.receipts.append({"payment": {k: historical_payment[k] for k in ("cart_id", "payment_id", "order_id", "status")}})
    get_current = g.get_mandate.side_effect
    g.get_mandate.side_effect = lambda key: historical_intent if key == "older_intent" else get_current(key)
    g.payment_status.return_value = historical_payment
    result = asyncio.run(a.prepare_repeat_from_receipt(s, "payment_id:payment_older"))
    assert "40 ₾" in result and s.pending["receipt_key"] == "payment_id:payment_older"
    g.payment_status.assert_called_once_with("payment_older")
    g.pay.assert_not_called()
    q = s.pending["quote_id"]
    assert "№1002" in asyncio.run(a.confirm_repeat_purchase(s, True, q))
    assert g.propose_intent.call_args.args[0]["natural_language_ka"].endswith("№999")
    g.pay.assert_called_once()


def test_historical_receipt_cannot_use_mismatched_payment_record(catalog):
    a, g, s, *_ = catalog
    older = deepcopy(s.carts["old_cart"])
    older.update(id="older_cart", intent_id="older_intent")
    s.carts["older_cart"] = older
    s.receipts.append({"payment": {**s.payment, "cart_id": "older_cart", "payment_id": "payment_older"}})
    g.get_mandate.side_effect = lambda _: {**s.intent, "id": "older_intent"}
    g.payment_status.return_value = {**s.payment, "cart_id": "wrong_cart"}
    assert "არაფერი შემიკვეთავს" in asyncio.run(a.prepare_repeat_from_receipt(s, "payment_id:payment_older"))
    g.pay.assert_not_called()
