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
