"""contracts/ მაგალითები უნდა ემთხვეოდეს Pydantic მოდელებს, რომ გუნდი ერთ ფორმატზე იმუშაოს."""
import json
from pathlib import Path

import pytest

from mandate.models import (
    CartMandate, CartRequest, CartResult, DecisionSubject, FundingRequest, IntentMandate, PaymentMandate,
    PaymentOutcomeRequest, PaymentRequest, Quote, VerifyResult,
)

C = Path(__file__).resolve().parent.parent / "contracts"


def load(name: str):
    return json.loads((C / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("fname,model", [
    ("intent_mandate.json", IntentMandate),
    ("cart_mandate.json", CartMandate),
    ("payment_mandate.json", PaymentMandate),
    ("quote.json", Quote),
    ("mandate_cart_request.json", CartRequest),
    ("mandate_cart_response.json", CartResult),
    ("mandate_funding_request.json", FundingRequest),
    ("mandate_payment_request.json", PaymentRequest),
    ("mandate_payment_outcome_request.json", PaymentOutcomeRequest),
    ("mandate_verify_response.json", VerifyResult),
])
def test_contract_examples_parse(fname, model):
    model.model_validate(load(fname))


@pytest.mark.parametrize("fname", ["firewall_decide_response.json", "firewall_human_decision_response.json",
                                   "firewall_verify_response.json"])
def test_firewall_subject_matches_mandate_model(fname):
    DecisionSubject.model_validate(load(fname)["subject"])


def test_example_chain_is_consistent():
    intent, cart, pm = load("intent_mandate.json"), load("cart_mandate.json"), load("payment_mandate.json")
    decision = load("firewall_human_decision_response.json")
    assert cart["intent_id"] == intent["id"] == pm["intent_id"] == decision["subject"]["intent_id"]
    assert pm["cart_id"] == cart["id"] == decision["subject"]["cart_id"]
    assert pm["amount"] == cart["total"] == decision["subject"]["amount"]
    assert pm["firewall_decision_id"] == decision["decision_id"]
    assert pm["human_approval_id"] == decision["human_approval"]["id"]
    assert pm["funding"]["hold_id"] == intent["state"]["hold_id"]
    assert intent["funding"]["hold_amount"]["amount_minor"] == 30000


def test_all_contract_files_are_valid_json():
    files = list(C.glob("*.json"))
    assert len(files) >= 30
    for f in files:
        json.loads(f.read_text(encoding="utf-8"))
