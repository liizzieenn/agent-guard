"""Quick replies carry ordinary chat messages, never checkout approval."""
from ui.components.quick_replies import suggestions


def test_thermos_question_has_combined_preferences():
    opts = suggestions("რა მოცულობის თერმოსი გინდათ და რა ბიუჯეტში? თუ მოცულობას მნიშვნელობა არ აქვს, მითხარით.")
    assert opts[0] == ("0.5 ლ · 50 ₾-მდე", "0.5 ლიტრიანი მინდა, 50 ლარამდე.")
    assert len(opts) == 4


def test_context_and_no_checkout_approval():
    assert any(label == "შავი" for label, _ in suggestions("რომელი ფერი გირჩევნიათ?"))
    assert suggestions("რომელი ფერი გნებავთ და დაადასტურებთ გადახდას?") == ()
    assert suggestions("ამ მაღაზიაში არის 0.5 ლ თერმოსი 50 ₾-ად.") == ()
    assert suggestions("სად მოგიტანოთ? მიუთითეთ მისამართი.") == ()
