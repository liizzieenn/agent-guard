"""მაღაზიის პარამეტრები გარემოს ცვლადებიდან (.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

STORE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """მარტივი .env წამკითხველი: KEY=VALUE, # კომენტარები. უკვე დაყენებულ ცვლადებს არ ცვლის."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    database_path: Path
    uploads_dir: Path
    public_url: str
    cookie_secure: bool
    session_days: int
    admin_email: str
    admin_password: str
    admin_name: str
    payment_mode: str  # mock | flitt | tbc
    tbc_base_url: str
    tbc_api_key: str
    tbc_client_id: str
    tbc_client_secret: str
    refund_window_days: int


def load_settings() -> Settings:
    _load_dotenv(STORE_DIR / ".env")
    env = os.environ.get
    public_url = env("STORE_PUBLIC_URL", "http://127.0.0.1:8000").rstrip("/")
    return Settings(
        database_path=Path(env("STORE_DATABASE_PATH", str(STORE_DIR / "data" / "store.sqlite3"))),
        uploads_dir=Path(env("STORE_UPLOADS_DIR", str(STORE_DIR / "uploads"))),
        public_url=public_url,
        cookie_secure=public_url.startswith("https://"),
        session_days=int(env("STORE_SESSION_DAYS", "30")),
        admin_email=env("STORE_ADMIN_EMAIL", "").strip().lower(),
        admin_password=env("STORE_ADMIN_PASSWORD", ""),
        admin_name=env("STORE_ADMIN_NAME", "ადმინი"),
        payment_mode=env("STORE_PAYMENT_MODE", "mock").strip().lower(),
        tbc_base_url=env("TBC_BASE_URL", "https://test-api.tbcbank.ge").rstrip("/"),
        tbc_api_key=env("TBC_API_KEY", ""),
        tbc_client_id=env("TBC_CLIENT_ID", ""),
        tbc_client_secret=env("TBC_CLIENT_SECRET", ""),
        refund_window_days=int(env("STORE_REFUND_WINDOW_DAYS", "14")),
    )
