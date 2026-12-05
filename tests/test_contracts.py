"""contracts/ მაგალითები უნდა ემთხვეოდეს Pydantic მოდელებს, რომ გუნდი ერთ ფორმატზე იმუშაოს."""
import json
from pathlib import Path

import pytest

from mandate.models import CartMandate, IntentMandate, PaymentMandate, Quote

C = Path(__file__).resolve().parent.parent / "contracts"


@pytest.mark.parametrize("fname,model", [
    ("intent_mandate.json", IntentMandate),
    ("cart_mandate.json", CartMandate),
    ("payment_mandate.json", PaymentMandate),
    ("quote.json", Quote),
])
def test_contract_examples_parse(fname, model):
    model.model_validate(json.loads((C / fname).read_text(encoding="utf-8")))


def test_all_contract_files_are_valid_json():
    files = list(C.glob("*.json"))
    assert len(files) >= 20
    for f in files:
        json.loads(f.read_text(encoding="utf-8"))
