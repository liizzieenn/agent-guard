"""ჩატში შემთხვევით ჩაწერილი ბარათის ნომრის დაფარვა, სანამ ტექსტი LLM-ს, ისტორიას ან ლოგს მიაღწევს.

ბარათს მომხმარებელი მხოლოდ UI-ის ფორმაში წერს (ui/components/card_form.py). თუ ჩატში დაწერა, 13–19 ციფრიანი
ნომერი, რომელიც Luhn-ს აკმაყოფილებს, „•••• 1111"-ად იცვლება.
"""
import re

CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def redact_cards(text: str) -> tuple[str, bool]:
    """→ (დაფარული ტექსტი, იყო თუ არა ბარათი)."""
    found = False

    def sub(m: re.Match) -> str:
        nonlocal found
        groups = re.split(r"([ -])", m.group(0))  # ციფრების ჯგუფები და გამყოფები
        for end in range(len(groups), 0, -2):  # ჯერ ყველაზე გრძელი (ნომრის მერე შეიძლება ვადა ეწეროს)
            digits = "".join(groups[:end:2])
            if 13 <= len(digits) <= 19 and _luhn(digits):
                found = True
                return f"•••• {digits[-4:]}" + "".join(groups[end:])
        return m.group(0)
    return CARD_RE.sub(sub, text), found
