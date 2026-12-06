"""One public Devnet wallet address per Agent Guard account; no signing keys."""
from solders.pubkey import Pubkey

from ui import db


def address_for_user(user_id: str) -> str | None:
    with db.connect() as conn:
        row = conn.execute("SELECT public_key FROM devnet_wallets WHERE user_id = ?", (user_id,)).fetchone()
        return row["public_key"] if row else None


def link(user_id: str, address: str) -> None:
    value = address.strip()
    if not 32 <= len(value) <= 44:
        raise ValueError("შეიყვანეთ მხოლოდ საფულის საჯარო მისამართი.")
    try:
        value = str(Pubkey.from_string(value))
    except ValueError:
        raise ValueError("შეიყვანეთ Solana-ს სწორი საჯარო მისამართი.") from None
    with db.connect() as conn:
        conn.execute("INSERT INTO devnet_wallets(user_id, public_key) VALUES (?, ?) "
                     "ON CONFLICT(user_id) DO UPDATE SET public_key=excluded.public_key", (user_id, value))


def unlink(user_id: str) -> None:
    with db.connect() as conn:
        conn.execute("DELETE FROM devnet_wallets WHERE user_id = ?", (user_id,))
