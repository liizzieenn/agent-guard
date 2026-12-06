"""Quick replies carry ordinary chat messages, never checkout approval."""
from ui.components.quick_replies import display_reply, suggestions


def test_thermos_question_has_combined_preferences():
    opts = suggestions("რა მოცულობის თერმოსი გინდათ და რა ბიუჯეტში? თუ მოცულობას მნიშვნელობა არ აქვს, მითხარით.")
    assert opts[0] == ("0.5 ლ · 50 ₾-მდე", "0.5 ლიტრიანი მინდა, 50 ლარამდე.")
    assert len(opts) == 4


def test_context_and_no_checkout_approval():
    assert suggestions("რომელი ფერი გირჩევნიათ?\nარჩევანი: თეთრი | წითელი") == (
        ("თეთრი", "თეთრი"), ("წითელი", "წითელი"))
    assert suggestions("რომელი ფერი გირჩევნიათ?") == (("ნებისმიერი ფერი", "ფერს მნიშვნელობა არ აქვს."),)
    assert suggestions("რომელი ზომა გინდათ?\nარჩევანი: 128 | 140") == (("128", "128"), ("140", "140"))
    assert not suggestions("გსურთ შეკვეთის დადასტურება?\nარჩევანი: დიახ | არა")
    assert suggestions("რომელი ფერი გნებავთ და დაადასტურებთ გადახდას?") == ()
    assert suggestions("ამ მაღაზიაში არის 0.5 ლ თერმოსი 50 ₾-ად.") == ()
    assert suggestions("სად მოგიტანოთ? მიუთითეთ მისამართი.") == ()


def test_options_are_not_duplicated_in_assistant_copy():
    question = "სხვა ტიპის შარვალი მოგიძებნოთ?"
    options = "არჩევანი: ჯინსი | სპორტული | არა, მხოლოდ კლასიკური"
    for sep in (" ", "\n"):
        answer = question + sep + options
        assert display_reply(answer) == question
        assert suggestions(answer)[0] == ("ჯინსი", "ჯინსი")
    assert "არჩევანი:" in display_reply("გსურთ შეკვეთის დადასტურება? არჩევანი: დიახ | არა")


def test_written_out_options_become_buttons():
    from ui.components.quick_replies import suggestions
    assert suggestions("ასეთი ვარიანტებია:\n- შავი\n- ლურჯი\n- თეთრი\nრომელი მოგწონთ?") == (
        ("შავი", "შავი"), ("ლურჯი", "ლურჯი"), ("თეთრი", "თეთრი"))
    assert suggestions("ცხელი თუ ცივი?") == (("ცხელი", "ცხელი"), ("ცივი", "ცივი"))
    assert suggestions("1. ბარათით\n2. ნაღდით\nრომლით გადაიხდით?") == ()  # payment stays typed/confirmed
