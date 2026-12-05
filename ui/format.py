"""UI-ის ფორმატირება: თანხა ლარში, დრო თბილისის მიხედვით, მაღაზიის სახელი. სუფთა ფუნქციები (ტესტირებადი)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from common.merchants import PAYMENT_METHODS_KA, merchant_name

TBILISI = ZoneInfo("Asia/Tbilisi")
MONTHS = ["იან", "თებ", "მარ", "აპრ", "მაი", "ივნ", "ივლ", "აგვ", "სექ", "ოქტ", "ნოე", "დეკ"]
WEEKDAYS = ["ორშაბათი", "სამშაბათი", "ოთხშაბათი", "ხუთშაბათი", "პარასკევი", "შაბათი", "კვირა"]


def gel(money: dict | int | None) -> str:
    """{"amount_minor": 26500} → „265₾", 24450 → „244.50₾"."""
    if money is None:
        return "—"
    minor = money["amount_minor"] if isinstance(money, dict) else money
    lari, tetri = divmod(minor, 100)
    return f"{lari}₾" if tetri == 0 else f"{lari}.{tetri:02d}₾"


def _parse(value: str | datetime) -> datetime:
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return dt.astimezone(TBILISI)


def tbilisi_time(value: str | datetime | None) -> str:
    """„5 დეკ, 16:06" თბილისის დროით."""
    if not value:
        return "—"
    t = _parse(value)
    return f"{t.day} {MONTHS[t.month - 1]}, {t:%H:%M}"


def deadline(value: str | datetime | None) -> str:
    """მიწოდების ვადა. შუაღამე = წინა დღის ბოლომდე: 2026-12-11T20:00Z → „11 დეკ (პარასკევი) ბოლომდე"."""
    if not value:
        return "ვადის გარეშე"
    t = _parse(value)
    if (t.hour, t.minute) == (0, 0):
        d = t - timedelta(days=1)
        return f"{d.day} {MONTHS[d.month - 1]} ({WEEKDAYS[d.weekday()]}) ბოლომდე"
    return f"{t.day} {MONTHS[t.month - 1]} ({WEEKDAYS[t.weekday()]}), {t:%H:%M}"


def day(value: str | datetime | None) -> str:
    """„9 დეკ" (მიწოდების თარიღი). შუაღამე = წინა დღის ბოლომდე, ისევე როგორც deadline-ში."""
    if not value:
        return "—"
    t = _parse(value)
    if (t.hour, t.minute) == (0, 0):
        t -= timedelta(days=1)
    return f"{t.day} {MONTHS[t.month - 1]}"


def address(ship_to: dict | None) -> tuple[str, str]:
    """(მიმღები · ტელეფონი, ქალაქი, მისამართი) — ორ ხაზად საჩვენებლად."""
    if not ship_to:
        return "—", ""
    who = f"{ship_to.get('recipient_ka', '')} · {ship_to.get('phone', '')}"
    where = f"{ship_to.get('city', '')}, {ship_to.get('address_ka', '')}"
    if ship_to.get("note_ka"):
        where += f" ({ship_to['note_ka']})"
    return who, where


def store(merchant_id: str) -> str:
    return merchant_name(merchant_id)


# გადახდილია ან შეკვეთა გაფორმდა (გადახდა კურიერთან): ორივე დასრულებული შეკვეთაა
ORDER_DONE = {"captured", "pay_on_delivery"}


def payment_method(code: str | None) -> str:
    return PAYMENT_METHODS_KA.get(code or "card_prepaid", code or "")


PAYMENT_STATUS_KA = {
    "captured": "გადახდილია",
    "pay_on_delivery": "შეკვეთილია, გადახდა კურიერთან",
    "requires_human": "ელოდება თქვენს დასტურს",
    "blocked": "დაბლოკილია",
    "rejected_by_human": "თქვენ უარყავით",
    "declined": "ბანკმა უარყო",
    "expired": "ვადა გაუვიდა",
    "pending_customer": "ელოდება ბარათის დადასტურებას",
    "capturing": "მუშავდება",
    "partially_refunded": "ნაწილი დაბრუნდა",
    "refunded": "თანხა დაბრუნდა",
    "refund_requested": "დაბრუნება მოთხოვნილია",
}

INTENT_STATUS_KA = {
    "pending_user": "ელოდება დასტურს",
    "awaiting_funds": "ელოდება ბარათს",
    "active": "აქტიურია",
    "consumed": "შესრულდა",
    "revoked": "გაუქმდა",
    "expired": "ვადა გაუვიდა",
    "funding_failed": "ბარათი ვერ დადასტურდა",
}
