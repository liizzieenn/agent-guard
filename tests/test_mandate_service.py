import copy

import pytest

from common.crypto import sha256_hash
from common.errors import ServiceError
from mandate.models import CartRequest, PaymentRequest, ProposeIntentRequest
from tests.conftest import INTENT_REQ, cart_req, priced


def active_intent(svc) -> dict:
    doc = svc.propose_intent(ProposeIntentRequest.model_validate(INTENT_REQ))
    return svc.approve_intent(doc["id"], "test")


def signed_cart(svc, intent=None, **q) -> dict:
    intent = intent or active_intent(svc)
    res = svc.create_cart(CartRequest.model_validate(cart_req(intent["id"], **q)))
    assert res.status == "signed", res.reasons
    return svc.get(res.cart_id)


# ---------- Intent ----------

def test_proposed_intent_is_unsigned_and_pending(svc):
    doc = svc.propose_intent(ProposeIntentRequest.model_validate(INTENT_REQ))
    assert doc["id"].startswith("im_") and doc["trace_id"].startswith("tr_")
    assert doc["status"] == "pending_user" and doc["signature"] is None
    assert doc["created_at"] == "2026-12-05T12:00:00Z" and doc["expires_at"] == "2026-12-06T12:00:00Z"


def test_approve_signs_intent(svc):
    intent = active_intent(svc)
    assert intent["status"] == "active" and intent["approved_by"]["method"] == "test"
    assert intent["signature"]["kid"] == "mandate-k1"
    assert svc.verify_mandate(intent).valid


def test_cannot_approve_twice(svc):
    intent = active_intent(svc)
    with pytest.raises(ServiceError) as e:
        svc.approve_intent(intent["id"])
    assert e.value.code == "INTENT_NOT_PENDING"


def test_cart_requires_approved_intent(svc):
    doc = svc.propose_intent(ProposeIntentRequest.model_validate(INTENT_REQ))
    with pytest.raises(ServiceError) as e:
        svc.create_cart(CartRequest.model_validate(cart_req(doc["id"])))
    assert e.value.code == "INTENT_NOT_APPROVED"


def test_revoked_intent_blocks_cart_and_fails_verify(svc):
    intent = active_intent(svc)
    svc.revoke_intent(intent["id"])
    with pytest.raises(ServiceError) as e:
        svc.create_cart(CartRequest.model_validate(cart_req(intent["id"])))
    assert e.value.code == "MANDATE_REVOKED"
    assert [x.code for x in svc.verify_mandate(intent).errors] == ["MANDATE_REVOKED"]


def test_expired_intent(svc, clock):
    intent = active_intent(svc)
    clock.advance(hours=25)
    with pytest.raises(ServiceError) as e:
        svc.create_cart(CartRequest.model_validate(cart_req(intent["id"], expires_at="2026-12-07T00:00:00Z")))
    assert e.value.code == "MANDATE_EXPIRED"
    assert "MANDATE_EXPIRED" in [x.code for x in svc.verify_mandate(intent).errors]


# ---------- Cart ----------

def test_happy_cart_is_signed_and_bound_to_intent(svc):
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    assert cart["intent_hash"] == sha256_hash(intent)
    assert cart["total"] == {"amount_minor": 24900, "currency": "GEL"}
    assert cart["items"][0]["attributes"] == {"size": "128"}
    assert cart["expires_at"] == "2026-12-05T12:20:00Z"
    assert svc.verify_chain(intent, cart).valid


@pytest.mark.parametrize("overrides,code", [
    ({"merchant_id": "store_x"}, "MERCHANT_NOT_ALLOWED"),
    (priced(10000, qty=5), "QUANTITY_EXCEEDED"),
    (priced(30000), "OVER_BUDGET"),  # 310₾ > 250₾ + 20%
    ({"total": {"amount_minor": 100, "currency": "GEL"}}, "TOTAL_MISMATCH"),
    ({"expires_at": "2026-12-05T11:59:00Z"}, "QUOTE_EXPIRED"),
])
def test_cart_rejections(svc, overrides, code):
    intent = active_intent(svc)
    req = cart_req(intent["id"], **overrides)
    if code == "MERCHANT_NOT_ALLOWED":
        req["merchant"]["id"] = "store_x"
    res = svc.create_cart(CartRequest.model_validate(req))
    assert res.status == "rejected" and res.cart_id is None
    assert code in [r.code for r in res.reasons]


def test_category_not_allowed(svc):
    intent = active_intent(svc)
    req = cart_req(intent["id"])
    req["products"][0]["category"] = "gift_card"
    res = svc.create_cart(CartRequest.model_validate(req))
    assert res.status == "rejected" and res.reasons[0].code == "CATEGORY_NOT_ALLOWED"


def test_small_over_budget_needs_human_then_approve(svc):
    intent = active_intent(svc)
    res = svc.create_cart(CartRequest.model_validate(cart_req(intent["id"], **priced(25500))))  # 265₾
    assert res.status == "needs_human" and [r.code for r in res.reasons] == ["OVER_BUDGET"]
    assert "265₾" in res.reasons[0].detail_ka and "6%" in res.reasons[0].detail_ka
    assert svc.get(res.cart_id)["signature"] is None
    with pytest.raises(ServiceError):  # ხელმოუწერელ კალათაზე გადახდა არ იქმნება
        svc.create_payment(PaymentRequest(cart_id=res.cart_id, firewall_decision_id="fd_x"))
    approved = svc.decide_cart(res.cart_id, "approve")
    assert approved.status == "signed" and approved.cart.human_approval_id.startswith("ha_")
    pm = svc.create_payment(PaymentRequest(cart_id=res.cart_id, firewall_decision_id="fd_x"))
    assert pm["human_approval_id"] == approved.cart.human_approval_id


def test_human_reject(svc):
    intent = active_intent(svc)
    res = svc.create_cart(CartRequest.model_validate(cart_req(intent["id"], **priced(25500))))
    assert svc.decide_cart(res.cart_id, "reject").status == "rejected"
    with pytest.raises(ServiceError) as e:
        svc.decide_cart(res.cart_id, "approve")
    assert e.value.code == "CART_NOT_PENDING"


def test_late_delivery_needs_human(svc):
    intent = active_intent(svc)
    res = svc.create_cart(CartRequest.model_validate(cart_req(intent["id"], delivery_eta="2026-12-14")))
    assert res.status == "needs_human" and res.reasons[0].code == "DELIVERY_LATE"


def test_late_delivery_block_policy(svc):
    req = copy.deepcopy(INTENT_REQ)
    req["hitl_policy"]["late_delivery"] = "block"
    intent = svc.approve_intent(svc.propose_intent(ProposeIntentRequest.model_validate(req))["id"])
    res = svc.create_cart(CartRequest.model_validate(cart_req(intent["id"], delivery_eta="2026-12-14")))
    assert res.status == "rejected"


def test_missing_product_info(svc):
    intent = active_intent(svc)
    req = cart_req(intent["id"])
    req["products"] = [{"sku": "OTHER", "title_ka": "x", "category": "kids_outerwear"}]
    with pytest.raises(ServiceError) as e:
        svc.create_cart(CartRequest.model_validate(req))
    assert e.value.code == "PRODUCT_INFO_MISSING"


# ---------- Payment ----------

def test_payment_mandate_happy_path(svc):
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    pm = svc.create_payment(PaymentRequest(cart_id=cart["id"], firewall_decision_id="fd_01"))
    assert pm["id"].startswith("pm_") and pm["cart_hash"] == sha256_hash(cart)
    assert pm["amount"] == cart["total"] and pm["payee"]["merchant_id"] == "store_b"
    assert pm["expires_at"] == "2026-12-05T12:12:00Z"  # min(now+12m, cart.expires_at)
    assert svc.verify_chain(intent, cart, pm).valid


def test_one_payment_per_cart_and_per_intent(svc):
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    svc.create_payment(PaymentRequest(cart_id=cart["id"], firewall_decision_id="fd_01"))
    with pytest.raises(ServiceError) as e:
        svc.create_payment(PaymentRequest(cart_id=cart["id"], firewall_decision_id="fd_02"))
    assert e.value.code == "DUPLICATE_PAYMENT"
    with pytest.raises(ServiceError) as e:  # იგივე intent-ით მეორე ყიდვა
        svc.create_cart(CartRequest.model_validate(cart_req(intent["id"])))
    assert e.value.code == "INTENT_CONSUMED"


# ---------- გაყალბების აღმოჩენა ----------

def test_tampered_cart_amount_detected(svc):
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    pm = svc.create_payment(PaymentRequest(cart_id=cart["id"], firewall_decision_id="fd_01"))
    evil_cart = copy.deepcopy(cart)
    evil_cart["total"]["amount_minor"] = 1
    codes = {e.code for e in svc.verify_chain(intent, evil_cart, pm).errors}
    assert {"MANDATE_SIGNATURE_INVALID", "CHAIN_MISMATCH"} <= codes


def test_tampered_payee_detected(svc):
    intent = active_intent(svc)
    cart = signed_cart(svc, intent)
    pm = svc.create_payment(PaymentRequest(cart_id=cart["id"], firewall_decision_id="fd_01"))
    evil = copy.deepcopy(pm)
    evil["payee"]["merchant_id"] = "attacker"
    codes = {e.code for e in svc.verify_chain(intent, cart, evil).errors}
    assert {"MANDATE_SIGNATURE_INVALID", "CHAIN_MISMATCH"} <= codes


def test_cart_from_other_intent_detected(svc):
    intent1, intent2 = active_intent(svc), active_intent(svc)
    cart = signed_cart(svc, intent1)
    assert "CHAIN_MISMATCH" in {e.code for e in svc.verify_chain(intent2, cart).errors}


def test_signature_from_other_key_rejected(svc, clock):
    from mandate.service import MandateService
    other = MandateService("mandate-k1", b"attacker-key", clock=clock)
    forged = other.approve_intent(other.propose_intent(ProposeIntentRequest.model_validate(INTENT_REQ))["id"])
    assert [e.code for e in svc.verify_mandate(forged).errors] == ["MANDATE_SIGNATURE_INVALID"]


def test_verify_garbage(svc):
    assert not svc.verify_mandate({"type": "nope"}).valid
    assert not svc.verify_chain({}, {}).valid
