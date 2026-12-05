import copy

import pytest

from common.crypto import sha256_hash
from common.errors import ServiceError
from mandate.models import CartRequest, PaymentRequest, ProposeIntentRequest
from mandate.service import MandateService, hold_amount_minor
from tests.conftest import INTENT_REQ, KEY


def proposed(svc) -> dict:
    return svc.propose_intent(ProposeIntentRequest.model_validate(INTENT_REQ))


def active_intent(svc, hold_id: str = "hd_test") -> dict:
    doc = svc.approve_intent(proposed(svc)["id"], "test")
    if doc["state"]["status"] == "awaiting_funds":
        doc = svc.set_funding(doc["id"], "held", hold_id)
    return doc


def cart_req(intent_id: str, merchant_id: str = "store_b", quote_id: str = "q_b_7781") -> CartRequest:
    return CartRequest(intent_id=intent_id, merchant_id=merchant_id, quote_id=quote_id)


def signed_cart(svc, intent=None, **kw) -> dict:
    intent = intent or active_intent(svc)
    res = svc.create_cart(cart_req(intent["id"], **kw))
    assert res.status == "signed", res.reasons
    return res.cart


def paid_mandate(svc, decisions, cart=None, **kw) -> dict:
    cart = cart or signed_cart(svc)
    return svc.create_payment(PaymentRequest(cart_id=cart["id"], decision_id=decisions.issue(cart, **kw)))


def reasons(res) -> list[str]:
    return [r.code for r in res.reasons]


def code(fn, *a) -> str:
    with pytest.raises(ServiceError) as e:
        fn(*a)
    return e.value.code


# ---------- Intent ----------

def test_proposed_intent_is_unsigned_pending_and_sizes_the_hold(svc):
    doc = proposed(svc)
    assert doc["id"].startswith("im_") and doc["trace_id"].startswith("tr_")
    assert doc["version"] == "2" and doc["signature"] is None
    assert doc["state"]["status"] == "pending_user" and "status" not in doc
    assert doc["funding"] == {"mode": "preauth_hold", "hold_amount": {"amount_minor": 30000, "currency": "GEL"}}
    assert doc["human_present_at_purchase"] is False
    assert doc["created_at"] == "2026-12-05T12:00:00Z" and doc["expires_at"] == "2026-12-06T12:00:00Z"


def test_hold_amount_rounds_up():
    assert hold_amount_minor(25000, 20) == 30000
    assert hold_amount_minor(1001, 20) == 1202  # 1201.2 → 1202
    assert hold_amount_minor(25000, 0) == 25000


def test_approve_signs_then_waits_for_funds(svc):
    intent = svc.approve_intent(proposed(svc)["id"], "test")
    assert intent["state"]["status"] == "awaiting_funds" and intent["approved_by"]["method"] == "test"
    assert intent["signature"]["kid"] == "mandate-k1"
    v = svc.verify(intent)
    assert v.valid and v.chain_ok and v.status == "awaiting_funds"


def test_funding_held_activates_and_failed_closes(svc):
    a = svc.approve_intent(proposed(svc)["id"])
    held = svc.set_funding(a["id"], "held", "hd_1")
    assert held["state"]["status"] == "active" and held["state"]["hold_id"] == "hd_1"
    assert held["signature"] == a["signature"]  # state-ის ცვლილება ხელმოწერას არ ეხება
    b = svc.approve_intent(proposed(svc)["id"])
    assert svc.set_funding(b["id"], "failed", "hd_2")["state"]["status"] == "funding_failed"
    assert code(svc.set_funding, b["id"], "held", "hd_2") == "INTENT_NOT_AWAITING_FUNDS"


def test_cart_mode_skips_funding(clock, quotes, decisions):
    svc = MandateService("mandate-k1", KEY, quotes, decisions, preauth_mode="cart", clock=clock)
    doc = proposed(svc)
    assert doc["funding"] == {"mode": "pay_on_cart", "hold_amount": None}
    assert doc["human_present_at_purchase"] is True
    assert svc.approve_intent(doc["id"])["state"]["status"] == "active"


def test_cannot_approve_twice(svc):
    intent = active_intent(svc)
    assert code(svc.approve_intent, intent["id"]) == "INTENT_NOT_PENDING"


def test_revoked_intent_rejects_cart_and_fails_verify(svc):
    intent = active_intent(svc)
    assert svc.revoke(intent["id"])["state"]["status"] == "revoked"
    res = svc.create_cart(cart_req(intent["id"]))
    assert res.status == "rejected" and reasons(res) == ["INTENT_NOT_ACTIVE"]
    v = svc.verify(intent)
    assert not v.valid and "MANDATE_REVOKED" in reasons(v)
    assert code(svc.revoke, intent["id"]) == "NOT_REVOCABLE"


def test_expired_intent(svc, clock):
    intent = active_intent(svc)
    clock.advance(hours=25)
    res = svc.create_cart(cart_req(intent["id"]))
    assert reasons(res) == ["INTENT_NOT_ACTIVE"] and svc.get(intent["id"])["state"]["status"] == "expired"
    assert "MANDATE_EXPIRED" in reasons(svc.verify(intent))


# ---------- Cart: მხოლოდ სტრუქტურა ----------

def test_cart_from_quote_id_is_signed_and_bound_to_intent(svc):
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    assert cart["intent_hash"] == sha256_hash(intent)
    assert cart["merchant"] == {"id": "store_b", "name_ka": "ბავშვთა სამყარო"}
    assert cart["total"] == {"amount_minor": 26500, "currency": "GEL"}
    assert cart["items"][0]["attributes"] == {"size": "128"}
    assert cart["shipping"]["delivery_eta"] == "2026-12-09T20:00:00Z"
    assert cart["expires_at"] == "2026-12-05T12:15:00Z"  # min(15 წთ, quote 12:20)
    assert cart["state"]["status"] == "signed" and "human_approval_id" not in cart
    assert cart["shipping"]["address"] == intent["ship_to"]  # მისამართი დადასტურებული მიზნიდან
    v = svc.verify(cart)
    assert v.valid and v.chain_ok


def test_over_budget_and_late_delivery_are_not_mandate_business(svc, quotes):
    """265₾ > 250₾ და გვიანი მიწოდება: ხელმოწერა ხდება, წესებს Firewall ამოწმებს."""
    quotes.add(quote_id="q_late", delivery_eta="2026-12-14T20:00:00Z")
    intent = active_intent(svc)
    assert svc.create_cart(cart_req(intent["id"])).status == "signed"
    assert svc.create_cart(cart_req(intent["id"], quote_id="q_late")).status == "signed"


@pytest.mark.parametrize("setup,req,expected", [
    (None, {"quote_id": "q_nope"}, "QUOTE_NOT_FOUND"),
    ({"quote_id": "q_old", "expires_at": "2026-12-05T11:59:00Z"}, {"quote_id": "q_old"}, "QUOTE_EXPIRED"),
    ({"quote_id": "q_sum", "total": {"amount_minor": 100, "currency": "GEL"}}, {"quote_id": "q_sum"},
     "QUOTE_TOTAL_MISMATCH"),
    ({"quote_id": "q_a", "merchant_id": "store_a"}, {"quote_id": "q_a", "merchant_id": "store_b"},
     "QUOTE_NOT_FOUND"),
])
def test_structural_rejections(svc, quotes, setup, req, expected):
    if setup:
        quotes.add(**setup)
    intent = active_intent(svc)
    res = svc.create_cart(cart_req(intent["id"], **req))
    assert res.status == "rejected" and res.cart_id is None and reasons(res) == [expected]


def test_quote_for_other_city_rejected(svc, quotes):
    """მისამართი თბილისშია, quote ბათუმის მიწოდებაზე: სხვა ფასი და ვადა, კალათა არ იწერება."""
    quotes.add(quote_id="q_batumi", shipping={"amount": {"amount_minor": 1000, "currency": "GEL"}, "city": "ბათუმი"})
    intent = active_intent(svc)
    assert reasons(svc.create_cart(cart_req(intent["id"], quote_id="q_batumi"))) == ["SHIP_CITY_MISMATCH"]


def test_ship_to_is_signed_with_the_intent(svc):
    intent = active_intent(svc)
    forged = copy.deepcopy(intent)
    forged["ship_to"]["address_ka"] = "სხვა მისამართი 1"
    assert svc.verify(intent).valid and not svc.verify(forged).valid


def test_quote_hash_and_merchant_mismatch(svc, quotes):
    q = quotes.add(quote_id="q_tampered")
    q["total"]["amount_minor"] = 1000  # შიგთავსი შეიცვალა, hash ძველია
    q["items"][0]["unit_price"]["amount_minor"] = 0
    quotes.quotes[("store_b", "q_x")] = {**quotes.add(quote_id="q_y"), "quote_id": "q_y"}  # სხვა id
    intent = active_intent(svc)
    assert reasons(svc.create_cart(cart_req(intent["id"], quote_id="q_tampered"))) == ["QUOTE_HASH_MISMATCH"]
    assert reasons(svc.create_cart(cart_req(intent["id"], quote_id="q_x"))) == ["MERCHANT_MISMATCH"]


def test_cart_needs_active_intent(svc):
    doc = svc.approve_intent(proposed(svc)["id"])  # awaiting_funds
    assert reasons(svc.create_cart(cart_req(doc["id"]))) == ["INTENT_NOT_ACTIVE"]


def test_merchant_down_fails_closed(svc, quotes):
    intent = active_intent(svc)
    quotes.down = True
    assert code(svc.create_cart, cart_req(intent["id"])) == "MERCHANT_UNAVAILABLE"


# ---------- Payment: მხოლოდ ხელმოწერილი allow-ით ----------

def test_payment_mandate_happy_path(svc, decisions):
    intent = active_intent(svc, hold_id="hd_42")
    cart = signed_cart(svc, intent)
    pm = paid_mandate(svc, decisions, cart, human_approval_id="ha_1")
    assert pm["id"].startswith("pm_") and pm["cart_hash"] == sha256_hash(cart)
    assert pm["intent_id"] == intent["id"] and pm["amount"] == cart["total"]
    assert pm["payee"] == {"merchant_id": "store_b", "name_ka": "ბავშვთა სამყარო"}
    assert pm["funding"] == {"mode": "preauth_hold", "hold_id": "hd_42", "provider": "tbc_checkout"}
    assert pm["human_approval_id"] == "ha_1" and pm["state"]["status"] == "issued"
    assert pm["expires_at"] == "2026-12-05T12:12:00Z"  # min(now+12m, cart 12:15)
    v = svc.verify(pm)
    assert v.valid and v.chain_ok
    # Intent ჯერ არ იხარჯება: მხოლოდ რეალური გადახდის შემდეგ
    assert svc.get(intent["id"])["state"]["status"] == "active"


@pytest.mark.parametrize("kw,expected", [
    ({"verdict": "ask_human"}, "DECISION_NOT_ALLOW"),
    ({"verdict": "block"}, "DECISION_NOT_ALLOW"),
    ({"ttl_min": -1}, "DECISION_EXPIRED"),
    ({"cart_hash": "sha256:other"}, "DECISION_SUBJECT_MISMATCH"),
    ({"amount": {"amount_minor": 1, "currency": "GEL"}}, "DECISION_SUBJECT_MISMATCH"),
    ({"merchant_id": "store_a"}, "DECISION_SUBJECT_MISMATCH"),
    ({"action": "refund"}, "DECISION_SUBJECT_MISMATCH"),
])
def test_payment_rejects_bad_decisions(svc, decisions, kw, expected):
    cart = signed_cart(svc)
    did = decisions.issue(cart, **kw)
    assert code(svc.create_payment, PaymentRequest(cart_id=cart["id"], decision_id=did)) == expected


def test_unknown_or_forged_decision(svc):
    cart = signed_cart(svc)
    assert code(svc.create_payment, PaymentRequest(cart_id=cart["id"], decision_id="fd_forged")) == "DECISION_INVALID"


def test_allow_for_cart_x_cannot_pay_cart_y(svc, decisions, quotes):
    quotes.add(quote_id="q_2")
    intent = active_intent(svc)
    x, y = signed_cart(svc, intent), signed_cart(svc, intent, quote_id="q_2")
    did = decisions.issue(x)
    assert code(svc.create_payment, PaymentRequest(cart_id=y["id"], decision_id=did)) == "DECISION_SUBJECT_MISMATCH"


def test_decision_is_single_use_and_one_payment_per_cart(svc, decisions, quotes):
    quotes.add(quote_id="q_2")
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    did = decisions.issue(cart)
    pm = svc.create_payment(PaymentRequest(cart_id=cart["id"], decision_id=did))
    # იგივე მოთხოვნის გამეორება idempotent-ია
    assert svc.create_payment(PaymentRequest(cart_id=cart["id"], decision_id=did))["id"] == pm["id"]
    assert code(svc.create_payment, PaymentRequest(cart_id=cart["id"], decision_id=decisions.issue(cart))) \
        == "DUPLICATE_PAYMENT"
    # მეორე კალათა, სანამ პირველი გადახდა მიმდინარეობს
    other = signed_cart(svc, intent, quote_id="q_2")
    assert code(svc.create_payment, PaymentRequest(cart_id=other["id"], decision_id=decisions.issue(other))) \
        == "PAYMENT_IN_PROGRESS"


def test_used_decision_rejected_on_other_attempt(svc, decisions, quotes):
    quotes.add(quote_id="q_2")
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    did = decisions.issue(cart)
    pm = svc.create_payment(PaymentRequest(cart_id=cart["id"], decision_id=did))
    svc.payment_outcome(pm["id"], "failed")
    svc.store.payment_by_cart.pop(cart["id"])  # ვითომ კალათა თავისუფალია: ერთჯერადობა მაინც იცავს
    svc._set_status(cart["id"], "signed")
    assert code(svc.create_payment, PaymentRequest(cart_id=cart["id"], decision_id=did)) == "DECISION_ALREADY_USED"


def test_firewall_down_fails_closed(svc, decisions):
    cart = signed_cart(svc)
    did = decisions.issue(cart)
    decisions.down = True
    assert code(svc.create_payment, PaymentRequest(cart_id=cart["id"], decision_id=did)) == "FIREWALL_UNAVAILABLE"


def test_payment_needs_active_intent_and_signed_cart(svc, decisions):
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    svc.revoke(intent["id"])
    assert code(svc.create_payment, PaymentRequest(cart_id=cart["id"], decision_id=decisions.issue(cart))) \
        == "INTENT_NOT_ACTIVE"
    cart2 = signed_cart(svc)
    svc.revoke(cart2["id"])
    assert code(svc.create_payment, PaymentRequest(cart_id=cart2["id"], decision_id=decisions.issue(cart2))) \
        == "CART_NOT_SIGNED"


# ---------- გადახდის შედეგი ----------

def test_captured_consumes_intent(svc, decisions):
    pm = paid_mandate(svc, decisions)
    done = svc.payment_outcome(pm["id"], "captured")
    assert done["state"]["status"] == "used"
    assert svc.get(pm["cart_id"])["state"]["status"] == "paid"
    assert svc.get(pm["intent_id"])["state"]["status"] == "consumed"
    assert reasons(svc.create_cart(cart_req(pm["intent_id"]))) == ["INTENT_NOT_ACTIVE"]
    assert code(svc.payment_outcome, pm["id"], "captured") == "PAYMENT_NOT_ISSUED"


def test_decline_keeps_intent_for_another_cart(svc, decisions, quotes):
    quotes.add(quote_id="q_2")
    intent = active_intent(svc)
    pm = paid_mandate(svc, decisions, signed_cart(svc, intent))
    svc.payment_outcome(pm["id"], "failed")
    assert svc.get(pm["cart_id"])["state"]["status"] == "abandoned"
    assert svc.get(intent["id"])["state"]["status"] == "active"
    other = signed_cart(svc, intent, quote_id="q_2")
    assert paid_mandate(svc, decisions, other)["state"]["status"] == "issued"


# ---------- გაყალბების აღმოჩენა ----------

def test_tampered_cart_amount_detected(svc):
    cart = signed_cart(svc)
    evil = copy.deepcopy(cart)
    evil["total"]["amount_minor"] = 1
    v = svc.verify(evil)
    assert not v.valid and "MANDATE_SIGNATURE_INVALID" in reasons(v)


def test_tampered_payee_detected(svc, decisions):
    pm = paid_mandate(svc, decisions)
    evil = copy.deepcopy(pm)
    evil["payee"]["merchant_id"] = "attacker"
    assert not svc.verify(evil).valid


def test_state_change_does_not_break_signature(svc):
    cart = signed_cart(svc)
    assert svc.verify({**cart, "state": {"status": "paid"}}).valid


def test_signature_from_other_key_rejected(svc, clock, quotes, decisions):
    other = MandateService("mandate-k1", b"attacker-key", quotes, decisions, clock=clock)
    forged = other.approve_intent(proposed(other)["id"])
    v = svc.verify(forged)
    assert not v.valid and {"MANDATE_SIGNATURE_INVALID", "MANDATE_UNKNOWN"} <= set(reasons(v))


def test_chain_detects_tampered_parent(svc):
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    svc.store.docs[intent["id"]]["constraints"]["max_total"]["amount_minor"] = 999999  # საცავის გაყალბება
    v = svc.verify(cart)
    assert v.valid and not v.chain_ok


def test_verify_garbage(svc):
    v = svc.verify({"type": "nope"})
    assert not v.valid and not v.chain_ok
