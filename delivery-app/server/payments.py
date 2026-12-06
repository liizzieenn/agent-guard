"""სატესტო ბარათით გადახდა (ნამდვილი ბანკი არ არის). ვინახავთ მხოლოდ ბოლო 4 ციფრს.

4111 1111 1111 1111 → გადის; 4000 0000 0000 0002 → ბანკი უარყოფს.
"""
import re
from datetime import UTC, datetime

DECLINED_TEST_CARD = "4000000000000002"


class PaymentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _luhn(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def charge_card(card: dict | None) -> str:
    """ამოწმებს ბარათს და „ჩამოჭრის“. აბრუნებს ბოლო 4 ციფრს."""
    if not card:
        raise PaymentError("CARD_REQUIRED", "შეიყვანეთ ბარათის მონაცემები.")
    number = re.sub(r"\D", "", str(card.get("number", "")))
    expiry = str(card.get("expiry", "")).strip()
    cvc = str(card.get("cvc", "")).strip()
    if not 13 <= len(number) <= 19 or not _luhn(number):
        raise PaymentError("CARD_INVALID", "ბარათის ნომერი არასწორია.")
    m = re.fullmatch(r"(\d{2})\s*/\s*(\d{2})", expiry)
    if not m or not 1 <= int(m.group(1)) <= 12:
        raise PaymentError("CARD_INVALID", "ვადა ჩაწერეთ ასე: MM/YY.")
    now = datetime.now(UTC)
    if (2000 + int(m.group(2)), int(m.group(1))) < (now.year, now.month):
        raise PaymentError("CARD_EXPIRED", "ბარათს ვადა გასული აქვს.")
    if not re.fullmatch(r"\d{3,4}", cvc):
        raise PaymentError("CARD_INVALID", "CVC არასწორია.")
    if number == DECLINED_TEST_CARD:
        raise PaymentError("CARD_DECLINED", "ბანკმა გადახდა უარყო.")
    return number[-4:]
