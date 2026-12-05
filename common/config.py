"""გარემოს ცვლადები (.env)."""
import os
from typing import Literal

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass


def env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None:
        raise RuntimeError(f"missing env var {name}")
    return value


def mandate_keys() -> tuple[str, bytes]:
    """(kid, key). dev-ში ნაგულისხმევი გასაღები ჩანს, რომ ადვილად ჩაირთოს."""
    return env("MANDATE_KID", "mandate-k1"), env("MANDATE_HMAC_KEY", "dev-only-mandate-key").encode()


def firewall_keys() -> tuple[str, bytes]:
    """Firewall-ის საკუთარი გასაღები. მხოლოდ Firewall-ის პროცესი კითხულობს."""
    return env("FIREWALL_KID", "fw-k1"), env("FIREWALL_HMAC_KEY", "dev-only-firewall-key").encode()


def adapter_keys() -> tuple[str, bytes]:
    """Payment adapter-ის გასაღები (payment event-ების ხელმოწერა, Firewall ამოწმებს)."""
    return env("ADAPTER_KID", "adapter-k1"), env("ADAPTER_HMAC_KEY", "dev-only-adapter-key").encode()


PreauthMode = Literal["intent", "cart"]


def preauth_mode() -> PreauthMode:
    """intent: hold Intent-ის დასტურისას (ძირითადი). cart: გადახდა Cart-ის შემდეგ (სარეზერვო, v0.1-ის მსგავსი)."""
    mode = env("PREAUTH_MODE", "intent")
    if mode not in ("intent", "cart"):
        raise RuntimeError(f"PREAUTH_MODE must be intent or cart, got {mode!r}")
    return mode  # type: ignore[return-value]


def ui_token() -> str:
    """ადამიანის ქმედებების ტოკენი (approve, revoke, ask_human-ის პასუხი). მხოლოდ UI-ის backend-შია."""
    return env("UI_TOKEN", "dev-ui-token")


def service_token() -> str:
    """სანდო სერვისებს შორის ტოკენი (adapter → Mandate service: funding, payments, outcome)."""
    return env("SERVICE_TOKEN", "dev-service-token")
