"""Prepare a local review checkout. No network calls or checkout transactions."""
from __future__ import annotations

import argparse
import os
import secrets
import sys
from pathlib import Path

from dotenv import dotenv_values


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--devnet", action="store_true", help="Enable the local storefront's Devnet option.")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    dotenv = root / ".env"
    if dotenv.is_symlink():
        parser.error(".env must not be a symlink")
    if not dotenv.exists():
        template = (root / ".env.example").read_text(encoding="utf-8")
        for name in ("MANDATE_HMAC_KEY", "FIREWALL_HMAC_KEY", "UI_TOKEN", "SERVICE_TOKEN", "ADAPTER_HMAC_KEY"):
            template = "\n".join(
                f"{name}={secrets.token_urlsafe(32)}" if line.startswith(name + "=") else line
                for line in template.split("\n")
            )
        template = template.replace("PAYMENT_MODE=\n", "PAYMENT_MODE=mock\n").replace(
            "AGENT_GUARD_JURY_MODE=0", "AGENT_GUARD_JURY_MODE=1")
        with os.fdopen(os.open(dotenv, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as handle:
            handle.write(template)
    values = dotenv_values(dotenv, interpolate=False)
    if args.devnet:
        wanted = {
            "STORE_SOLANA_CHECKOUT": "1",
            "STORE_SOLANA_PRIMARY": "1",
            "MY_STORE_URL": "http://127.0.0.1:8000",
            "PAYMENT_MODE": "mock",
            "TBC_MODE": "mock",
        }
        for name, value in wanted.items():
            configured = os.environ.get(name, values.get(name))
            allowed = {None, value}
            if name == "MY_STORE_URL":
                allowed.update({"http://localhost:8000", "http://localhost:8000/", value + "/"})
            if configured not in allowed or values.get(name) not in allowed:
                parser.error(f"{name} conflicts with the demo configuration. Check it in the checkout environment and .env.")
        if "STORE_DATABASE_PATH" in values or "STORE_DATABASE_PATH" in os.environ or (root / "my-store" / ".env").exists():
            parser.error("Use a clean checkout with the storefront's default data path for this setup.")
        sys.path.insert(0, str(root / "my-store"))
        from server.db import connect, init_db
        from server.solana_pay import StoreSolana
        old_umask = os.umask(0o077)
        try:
            address = StoreSolana(root / "my-store" / "data").address
        finally:
            os.umask(old_umask)
        for configured in (os.environ.get("SOLANA_WALLET_STORE_MAIN"), values.get("SOLANA_WALLET_STORE_MAIN")):
            if configured not in (None, address):
                parser.error("SOLANA_WALLET_STORE_MAIN differs from this checkout's storefront wallet.")
        database = root / "my-store" / "data" / "store.sqlite3"
        init_db(database)
        conn = connect(database)
        try:
            conn.execute("UPDATE store_settings SET value = ? WHERE key = ?", ("1", "solana_enabled"))
            conn.commit()
        finally:
            conn.close()
        wanted["SOLANA_WALLET_STORE_MAIN"] = address
        with dotenv.open("a", encoding="utf-8") as handle:
            for name, value in wanted.items():
                if name not in values:
                    handle.write(f"\n{name}={value}\n")
        print("Devnet enabled. Use your own funded Devnet payer. No transaction was sent.")
    if not (os.environ.get("ANTHROPIC_API_KEY") or values.get("ANTHROPIC_API_KEY")):
        print("Add your own ANTHROPIC_API_KEY to the local .env for live AI chat.")
    print("Start the stack with bash scripts/run_all.sh or Windows scripts/run_all.ps1.")


if __name__ == "__main__":
    main()
