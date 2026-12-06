"""მომხმარებლისთვის მიბმული სატესტო ბარათის პროფილები.

SQLite-ში ინახება მხოლოდ პროფილის ID და UI მეტამონაცემები. სატესტო ბანკის ნომერი/CVC
მხოლოდ mock checkout-ის დროს ივსება და ბაზაში არ იწერება.
"""
from dataclasses import dataclass, replace

from ui import db


class PaymentMethodError(ValueError):
    """გადახდის მეთოდის მომხმარებლისთვის გასაგები შეცდომა."""


@dataclass(frozen=True)
class DemoCard:
    profile_id: str
    brand: str
    last4: str
    outcome: str
    is_default: bool = False
    linked_at: str | None = None

    @property
    def label(self) -> str:
        return f"{self.brand} ···· {self.last4}"


_PROFILES = {
    "visa_approved": DemoCard("visa_approved", "Visa", "6666", "დამტკიცებული სატესტო გადახდა"),
    "visa_declined": DemoCard("visa_declined", "Visa", "0002", "უარყოფილი სატესტო გადახდა"),
}

# სატესტო ბარათები, რომლებსაც მაღაზიის ორივე ბანკი იცნობს: mock და Flitt sandbox (STORE_PAYMENT_MODE=flitt).
# 4444 5555 1111 6666 Flitt-ის სატესტო ბარათია (3D Secure-ის გარეშე). მომხმარებლის მონაცემი არ არის.
_MOCK_CREDENTIALS = {
    "visa_approved": {
        "number": "4444555511116666", "expiry": "12/30", "cvc": "123", "holder": "AGENT GUARD DEMO",
    },
    "visa_declined": {
        "number": "4000000000000002", "expiry": "12/30", "cvc": "123", "holder": "AGENT GUARD DEMO",
    },
}


def demo_catalog() -> tuple[DemoCard, ...]:
    """სატესტო პროფილები, სრული ბარათის მონაცემების გარეშე."""
    return tuple(_PROFILES.values())


def for_user(user_id: str) -> list[DemoCard]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT profile_id, is_default, linked_at FROM demo_payment_methods "
            "WHERE user_id = ? ORDER BY is_default DESC, linked_at, profile_id",
            (user_id,),
        ).fetchall()
    return [replace(_profile(row["profile_id"]), is_default=bool(row["is_default"]),
                    linked_at=row["linked_at"]) for row in rows]


def default_for_user(user_id: str) -> DemoCard | None:
    return next((card for card in for_user(user_id) if card.is_default), None)


def link_demo(user_id: str, profile_id: str) -> None:
    _profile(profile_id)
    with db.connect() as conn:
        exists = conn.execute(
            "SELECT 1 FROM demo_payment_methods WHERE user_id = ? AND profile_id = ?",
            (user_id, profile_id),
        ).fetchone()
        if exists:
            return
        is_default = not conn.execute(
            "SELECT 1 FROM demo_payment_methods WHERE user_id = ? LIMIT 1", (user_id,)
        ).fetchone()
        conn.execute(
            "INSERT INTO demo_payment_methods (user_id, profile_id, is_default, linked_at) VALUES (?, ?, ?, ?)",
            (user_id, profile_id, int(is_default), db.now()),
        )


def set_default(user_id: str, profile_id: str) -> None:
    _profile(profile_id)
    with db.connect() as conn:
        exists = conn.execute(
            "SELECT 1 FROM demo_payment_methods WHERE user_id = ? AND profile_id = ?",
            (user_id, profile_id),
        ).fetchone()
        if not exists:
            raise PaymentMethodError("ეს სატესტო ბარათი თქვენს ანგარიშზე მიბმული არ არის.")
        conn.execute("UPDATE demo_payment_methods SET is_default = 0 WHERE user_id = ?", (user_id,))
        conn.execute(
            "UPDATE demo_payment_methods SET is_default = 1 WHERE user_id = ? AND profile_id = ?",
            (user_id, profile_id),
        )


def unlink(user_id: str, profile_id: str) -> bool:
    _profile(profile_id)
    with db.connect() as conn:
        row = conn.execute(
            "SELECT is_default FROM demo_payment_methods WHERE user_id = ? AND profile_id = ?",
            (user_id, profile_id),
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            "DELETE FROM demo_payment_methods WHERE user_id = ? AND profile_id = ?",
            (user_id, profile_id),
        )
        if row["is_default"]:
            next_card = conn.execute(
                "SELECT profile_id FROM demo_payment_methods WHERE user_id = ? "
                "ORDER BY linked_at, profile_id LIMIT 1",
                (user_id,),
            ).fetchone()
            if next_card:
                conn.execute(
                    "UPDATE demo_payment_methods SET is_default = 1 "
                    "WHERE user_id = ? AND profile_id = ?",
                    (user_id, next_card["profile_id"]),
                )
    return True


def checkout_credentials(user_id: str, profile_id: str) -> dict[str, str]:
    """დაბრუნდეს მხოლოდ ანგარიშზე მიბმული პროფილის mock მონაცემები, checkout-ის ერთჯერადი ზარისთვის."""
    _profile(profile_id)
    with db.connect() as conn:
        linked = conn.execute(
            "SELECT 1 FROM demo_payment_methods WHERE user_id = ? AND profile_id = ?",
            (user_id, profile_id),
        ).fetchone()
    if not linked:
        raise PaymentMethodError("ეს სატესტო ბარათი თქვენს ანგარიშზე მიბმული არ არის.")
    return dict(_MOCK_CREDENTIALS[profile_id])


def _profile(profile_id: str) -> DemoCard:
    try:
        return _PROFILES[profile_id]
    except KeyError:
        raise PaymentMethodError("უცნობი სატესტო ბარათია.") from None
