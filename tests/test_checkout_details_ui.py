"""Checkout form tests: no addresses in chat, no implicit consent, and only offered methods."""
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from ui import addresses, auth
from ui.components import checkout_details

_PREFIX = "checkout_details_test_form"
_HOME = {"recipient_ka": "სატესტო მომხმარებელი", "phone": "555 00 11 22", "city": "თბილისი",
         "address_ka": "სატესტო ქუჩა 2", "note_ka": ""}


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "checkout.db"))
    user = auth.register("სატესტო მომხმარებელი", "checkout@example.ge", "ლოკალური-ტესტი-123")
    monkeypatch.setattr(checkout_details, "require_user", lambda: user)
    calls = Mock()
    monkeypatch.setattr(checkout_details, "act", calls)

    def app(**pending):
        p = {"kind": "checkout_details", "merchant_id": "store_main", "form_id": "test_form",
             "sku": "MS-3", "title": "ტერმოსი", "payment_methods": ["card_prepaid", "cash_on_delivery"], **pending}
        script = """from types import SimpleNamespace
from ui.components.checkout_details import checkout_details
def submit(*args): pass
def cancel(*args): pass
agent = SimpleNamespace(submit_checkout_details=submit, cancel_checkout_details=cancel)
checkout_details(agent, %r)
""" % p
        return AppTest.from_string(script).run()

    return app, user, calls


def test_saved_address_requires_explicit_selection_and_passes_id_only(checkout):
    app, user, calls = checkout
    addresses.remember(user.id, {**_HOME, "address_ka": "პირველი ქუჩა 12"})
    recent = addresses.remember(user.id, _HOME)
    at = app()
    pick = at.radio(key=f"{_PREFIX}_address_pick")
    assert pick.value is None and pick.options[0] == "კი, გამოვიყენოთ ეს მისამართი"
    assert "სატესტო ქუჩა 2" in " ".join(m.value for m in at.markdown)
    assert at.number_input(key=f"{_PREFIX}_quantity").value == 1
    assert at.number_input(key=f"{_PREFIX}_budget").value is None
    assert at.radio(key=f"{_PREFIX}_payment").value is None
    at.button(key=f"{_PREFIX}_submit").click().run()
    calls.assert_not_called()
    assert any("აირჩიეთ შენახული მისამართი" in item.value for item in at.error)

    at.radio(key=f"{_PREFIX}_address_pick").set_value(recent.id).run()
    assert not at.text_input
    at.number_input(key=f"{_PREFIX}_budget").set_value(55.5)
    at.radio(key=f"{_PREFIX}_payment").set_value("cash_on_delivery")
    at.button(key=f"{_PREFIX}_submit").click().run()
    assert not at.exception
    calls.assert_called_once()
    assert not calls.call_args.kwargs  # deliberately no user_text
    assert calls.call_args.args[0].__name__ == "submit"
    assert calls.call_args.args[1] == {"form_id": "test_form", "address_id": recent.id, "new_address": None,
                                       "quantity": 1, "max_total_gel": 55.5,
                                       "payment_method": "cash_on_delivery", "remember": True}


def test_new_address_validates_required_fields_and_remember_opt_out(checkout):
    app, _, calls = checkout
    at = app(requires_size=True, requires_color=True, size="M", color_preference_ka="შავი",
             payment_methods=["card_on_delivery", "card_prepaid", "unknown"])
    assert at.radio(key=f"{_PREFIX}_payment").options == ["ბარათით წინასწარ"]
    assert at.text_input(key=f"{_PREFIX}_size").value == "M"
    assert at.text_input(key=f"{_PREFIX}_color").value == "შავი"
    at.number_input(key=f"{_PREFIX}_quantity").set_value(2)
    at.number_input(key=f"{_PREFIX}_budget").set_value(80.0)
    at.radio(key=f"{_PREFIX}_payment").set_value("card_prepaid")
    at.button(key=f"{_PREFIX}_submit").click().run()
    assert any("შეავსეთ" in item.value for item in at.error)
    calls.assert_not_called()

    for widget, field in (("recipient", "recipient_ka"), ("phone", "phone"), ("city", "city"), ("street", "address_ka")):
        at.text_input(key=f"{_PREFIX}_{widget}").set_value(f"  {_HOME[field]}   ")
    at.checkbox(key=f"{_PREFIX}_remember").uncheck()
    at.button(key=f"{_PREFIX}_submit").click().run()
    assert not at.exception
    calls.assert_called_once()
    assert not calls.call_args.kwargs
    assert calls.call_args.args[1] == {"form_id": "test_form", "address_id": None, "new_address": _HOME,
                                       "quantity": 2, "max_total_gel": 80.0, "remember": False,
                                       "payment_method": "card_prepaid", "size": "M", "color_preference_ka": "შავი"}


def test_missing_payment_options_cannot_submit_and_cancel_is_distinct(checkout):
    app, _, calls = checkout
    at = app(payment_methods=[])
    assert not at.exception
    assert not any(button.key == f"{_PREFIX}_submit" for button in at.button)
    assert any("მეთოდი ვერ დადასტურდა" in warning.value for warning in at.warning)
    at.button(key=f"{_PREFIX}_cancel").click().run()
    calls.assert_called_once()
    assert calls.call_args.args[0].__name__ == "cancel"
    assert len(calls.call_args.args) == 1
