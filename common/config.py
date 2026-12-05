"""გარემოს ცვლადები (.env)."""
import os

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
    """Firewall-ის საკუთარი გასაღები (decide-ის ხელმოწერა). mandate გასაღებისგან დამოუკიდებელია."""
    return env("FIREWALL_KID", "fw-k1"), env("FIREWALL_HMAC_KEY", "dev-only-firewall-key").encode()


def adapter_keys() -> tuple[str, bytes]:
    """Payment adapter-ის გასაღები (merchant_payment_event-ის ხელმოწერა)."""
    return env("ADAPTER_KID", "adapter-k1"), env("ADAPTER_HMAC_KEY", "dev-only-adapter-key").encode()
