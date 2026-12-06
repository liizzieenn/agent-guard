"""მომხმარებლის მიერ დასამახსოვრებლად მითითებული პრეფერენციები და სატესტო გამოწერის ჩანაწერები."""
import re
import uuid
from dataclasses import asdict, dataclass

from common.redact import redact_cards
from ui import db

MAX_DETAILS = 500
INTERVALS = {"weekly", "monthly", "quarterly", "yearly", "custom"}
KINDS = {"membership", "product"}


@dataclass(frozen=True)
class Preference:
    topic: str
    details_ka: str
    updated_at: str


@dataclass(frozen=True)
class SubscriptionRecord:
    id: str
    kind: str
    name_ka: str
    product_ka: str
    price_minor: int | None
    interval: str
    details_ka: str
    created_at: str
    updated_at: str


def _text(value: object, field: str, limit: int = MAX_DETAILS) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field}: ტექსტი აუცილებელია")
    text = " ".join(value.split())
    if not text or len(text) > limit:
        raise ValueError(f"{field}: ტექსტი უნდა იყოს 1–{limit} სიმბოლო")
    if redact_cards(text)[1] or re.search(r"(?<!\d)(?:\+?995[\s-]?)?(?:\d[\s-]?){8,10}\d(?!\d)", text):
        raise ValueError("ბარათის ან ტელეფონის მონაცემები პირად ჩანაწერში არ შეინახება")
    return text


def preferences(user_id: str) -> list[Preference]:
    with db.connect() as conn:
        rows = conn.execute("SELECT topic, details_ka, updated_at FROM agent_preferences "
                            "WHERE user_id = ? ORDER BY topic", (user_id,)).fetchall()
    return [Preference(**dict(row)) for row in rows]


def remember(user_id: str, topic: str, details_ka: str) -> Preference:
    topic = _text(topic, "topic", 60).casefold()
    details = _text(details_ka, "details_ka")
    updated_at = db.now()
    with db.connect() as conn:
        conn.execute("INSERT INTO agent_preferences (user_id, topic, details_ka, updated_at) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT(user_id, topic) DO UPDATE SET details_ka = excluded.details_ka, "
                     "updated_at = excluded.updated_at", (user_id, topic, details, updated_at))
    return Preference(topic, details, updated_at)


def forget(user_id: str, topic: str) -> bool:
    with db.connect() as conn:
        return conn.execute("DELETE FROM agent_preferences WHERE user_id = ? AND topic = ?",
                            (user_id, topic.casefold())).rowcount > 0


def subscription_records(user_id: str) -> list[SubscriptionRecord]:
    with db.connect() as conn:
        rows = conn.execute("SELECT id, kind, name_ka, product_ka, price_minor, interval, details_ka, "
                            "created_at, updated_at FROM subscription_records WHERE user_id = ? "
                            "ORDER BY updated_at DESC, id", (user_id,)).fetchall()
    return [SubscriptionRecord(**dict(row)) for row in rows]


def save_subscription_record(user_id: str, kind: str, name_ka: str, product_ka: str,
                             price_gel: float | None, interval: str, details_ka: str = "") -> SubscriptionRecord:
    if kind not in KINDS:
        raise ValueError("გამოწერის ტიპი უნდა იყოს membership ან product")
    if interval not in INTERVALS:
        raise ValueError("განახლების პერიოდი არასწორია")
    name = _text(name_ka, "name_ka", 120)
    product = _text(product_ka, "product_ka", 160) if product_ka else ""
    details = _text(details_ka, "details_ka") if details_ka else ""
    if price_gel is None:
        price_minor = None
    elif isinstance(price_gel, bool) or not 0 <= price_gel <= 100000:
        raise ValueError("price_gel: თანხა უნდა იყოს 0–100000 ლარი")
    else:
        price_minor = round(price_gel * 100)
    now = db.now()
    record = SubscriptionRecord(
        id="plan_" + uuid.uuid4().hex[:16], kind=kind, name_ka=name, product_ka=product,
        price_minor=price_minor, interval=interval, details_ka=details, created_at=now, updated_at=now,
    )
    with db.connect() as conn:
        conn.execute("INSERT INTO subscription_records "
                     "(id, user_id, kind, name_ka, product_ka, price_minor, interval, details_ka, created_at, updated_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (record.id, user_id, record.kind, record.name_ka, record.product_ka, record.price_minor,
                      record.interval, record.details_ka, record.created_at, record.updated_at))
    return record


def remove_subscription_record(user_id: str, record_id: str) -> bool:
    with db.connect() as conn:
        return conn.execute("DELETE FROM subscription_records WHERE id = ? AND user_id = ?",
                            (record_id, user_id)).rowcount > 0


def export(user_id: str) -> dict:
    return {
        "agent_preferences": [asdict(p) for p in preferences(user_id)],
        "saved_subscription_plans": [asdict(r) for r in subscription_records(user_id)],
    }


class AgentData:
    """აგენტისთვის user_id-ით შეზღუდული ადაპტერი; გამოწერის ჩანაწერი მაღაზიაში აქტივაციას არ ნიშნავს."""

    def devnet_wallet(self, user_id: str) -> str | None:
        from ui.devnet_wallets import address_for_user
        return address_for_user(user_id)

    def repeat_demo_card(self, user_id: str, last4: str) -> dict | None:
        """Resolve only the same currently linked synthetic card, never a real card."""
        from ui import payment_methods

        cards = [card for card in payment_methods.for_user(user_id) if card.last4 == last4]
        if len(cards) != 1:
            return None
        try:
            return payment_methods.checkout_credentials(user_id, cards[0].profile_id)
        except payment_methods.PaymentMethodError:
            return None

    def default_demo_card_last4(self, user_id: str) -> str | None:
        from ui import payment_methods

        card = payment_methods.default_for_user(user_id)
        return card.last4 if card else None

    def context(self, user_id: str) -> dict:
        return {
            "preferences": [asdict(p) for p in preferences(user_id)],
            "saved_subscription_plans": [asdict(r) for r in subscription_records(user_id)],
            "subscription_notice": "ეს ჩანაწერები მხოლოდ Agent Guard-შია შენახული; მაღაზიაში აქტიური არ არის.",
        }

    def remember_preference(self, user_id: str, topic: str, details_ka: str) -> dict:
        return asdict(remember(user_id, topic, details_ka))

    def forget_preference(self, user_id: str, topic: str) -> bool:
        return forget(user_id, topic)

    def save_subscription_plan(self, user_id: str, kind: str, name_ka: str, product_ka: str,
                               price_gel: float | None, interval: str, details_ka: str = "") -> dict:
        return asdict(save_subscription_record(user_id, kind, name_ka, product_ka,
                                               price_gel, interval, details_ka))

    def remove_subscription_plan(self, user_id: str, record_id: str) -> bool:
        return remove_subscription_record(user_id, record_id)
