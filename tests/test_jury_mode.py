import asyncio
import copy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agent.loop import Session, ShoppingAgent, ToolError
from common.errors import ServiceError
from common.merchants import checkout_allowed
from firewall import rules
from mandate.models import PaymentRequest, ProposeIntentRequest
from tests.conftest import INTENT_REQ, T0
from tests.test_firewall_decide import cart_doc, intent_doc
from tests.test_mandate_service import cart_req, signed_cart
from tests.test_payment_adapter import World


def test_only_local_primary_store_can_checkout(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    assert checkout_allowed("store_main")
    assert not any(checkout_allowed(m) for m in ("store_a", "store_b", "store_c", "unknown"))
    monkeypatch.setenv("MY_STORE_URL", "https://example.invalid")
    assert not checkout_allowed("store_main")


def test_mandate_rejects_comparison_store_even_for_old_cart(monkeypatch, svc, decisions):
    previous = signed_cart(svc)
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    with pytest.raises(ServiceError) as e:
        svc.propose_intent(ProposeIntentRequest.model_validate(INTENT_REQ))
    assert e.value.code == "COMPARISON_ONLY"
    reject = svc.create_cart(cart_req(previous["intent_id"]))
    assert reject.status == "rejected"
    assert reject.reasons[0].code == "COMPARISON_ONLY"
    with pytest.raises(ServiceError) as e:
        svc.create_payment(PaymentRequest(cart_id=previous["id"], decision_id=decisions.issue(previous)))
    assert e.value.code == "COMPARISON_ONLY"
    allowed = copy.deepcopy(INTENT_REQ)
    allowed["constraints"]["allowed_merchants"] = ["store_main"]
    intent = svc.propose_intent(ProposeIntentRequest.model_validate(allowed))
    assert intent["funding"]["mode"] == "merchant_checkout"


def test_jury_comparison_needs_no_address_and_runs_inspection(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    monkeypatch.setenv("MY_STORE_URL", "http://127.0.0.1:8000")
    guard = Mock()
    guard.inspect.return_value = {"verdict": "blocked", "sanitized_content": {"title_ka": "გასუფთავებული"}}
    async def merchant_call(merchant, name, args):
        assert merchant == "store_b" and name == "search_products" and args["query_ka"] == "ქურთუკი"
        return [{"sku": "example", "title_ka": "ნიმუში"}]
    m = SimpleNamespace(ids=["store_main", "store_b"], call=merchant_call)
    a = ShoppingAgent(guard, m, llm=Mock())
    s = Session()
    offers = asyncio.run(a._exec(s, "search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი"}))
    assert offers[0]["comparison_only"] and offers[0]["firewall"]["verdict"] == "blocked"
    assert offers[0]["title_ka"] == "გასუფთავებული"
    assert guard.inspect.call_args.args[0]["intent_id"] is None
    guard.propose_intent.assert_not_called()
    s.carts["old"] = {"merchant": {"id": "store_b"}}
    with pytest.raises(ToolError):
        a._request_payment(s, "old")
    guard.pay.assert_not_called()


def test_firewall_blocks_comparison_store_even_with_human_override(monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    i = intent_doc()
    c = cart_doc(i)
    cfg = rules.load_rules()
    reasons = rules.evaluate_pay({"intent_mandate": i, "cart_mandate": c}, rules.DecideContext(T0, []), cfg)
    assert any(r.code == "COMPARISON_ONLY" for r in reasons)
    assert rules.resolve(reasons, cfg, human_approved=True).verdict == "block"

def test_payment_adapter_does_not_capture_an_old_comparison_cart(monkeypatch):
    world = World()
    _, cart = world.ready_cart()
    monkeypatch.setenv("AGENT_GUARD_JURY_MODE", "1")
    payment = world.pay_cart(cart)
    assert payment["status"] == "blocked"
    assert "COMPARISON_ONLY" in payment["decision"]["reason_codes"]
    assert world.provider.completions == []
