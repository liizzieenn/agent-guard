"""ტერმინალიდან საცდელი გაშვება (სერვისები უნდა მუშაობდეს: scripts/run_all.sh ან scripts\\run_all.ps1).

python -m agent.cli
"""
import asyncio
import os
import sys
from pathlib import Path

import httpx

from common.config import env

from .clients import Guard, Merchants
from .loop import Session, ShoppingAgent


NO_KEY_KA = """
❌ Claude API-ის გასაღები ვერ ვიპოვე, ამიტომ აგენტი ვერ ჩაირთვება.

გააკეთეთ ერთ-ერთი:
  1. პროექტის ფესვში, ფაილ .env-ში ჩაწერეთ:   ANTHROPIC_API_KEY=sk-ant-...
     (.env არ არსებობს? Windows: Copy-Item .env.example .env   Linux/macOS: cp .env.example .env)
  2. ან მხოლოდ ამ ტერმინალისთვის:
       PowerShell:  $env:ANTHROPIC_API_KEY = "sk-ant-..."
       bash:        export ANTHROPIC_API_KEY=sk-ant-...
  3. ან შედით ბრაუზერით: ant auth login

გასაღები .env-ში რჩება და git-ში არ ხვდება. შემდეგ თავიდან გაუშვით: python -m agent.cli
"""

AUTH_FAILED_KA = """
❌ Claude API-მ გასაღები არ მიიღო (არასწორი ან გაუქმებული). შეამოწმეთ ANTHROPIC_API_KEY .env-ში.
"""


def has_credentials() -> bool:
    """ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN ან `ant auth login`-ის პროფილი."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        value = os.environ.get(name, "").strip()
        if value:
            return True
        os.environ.pop(name, None)  # ცარიელი ცვლადი (.env-დან) პროფილს არ უნდა ფარავდეს
    if os.environ.get("ANTHROPIC_PROFILE"):
        return True
    dirs = [Path.home() / ".config" / "anthropic"]
    if os.environ.get("APPDATA"):
        dirs.append(Path(os.environ["APPDATA"]) / "anthropic")
    return any(d.is_dir() and any(d.iterdir()) for d in dirs)


def build_agent() -> ShoppingAgent:
    guard = Guard(httpx.Client(base_url=env("MANDATE_URL", "http://127.0.0.1:8001")),
                  httpx.Client(base_url=env("FIREWALL_URL", "http://127.0.0.1:8002")),
                  httpx.Client(base_url=env("PAYMENT_URL", "http://127.0.0.1:8003")))
    merchants = Merchants({"store_a": env("STORE_A_MCP_URL", "http://127.0.0.1:8101/mcp"),
                           "store_b": env("STORE_B_MCP_URL", "http://127.0.0.1:8102/mcp")},
                          names={"store_a": "პატარა მთა", "store_b": "ზამთრის ბაზა"})
    return ShoppingAgent(guard, merchants)


async def main() -> None:
    import anthropic

    if not has_credentials():
        print(NO_KEY_KA)
        sys.exit(1)
    agent, s = build_agent(), Session()
    print("Agent Guard 🛡️  (გასასვლელად: exit)")
    while True:
        text = input("\nთქვენ: ").strip()
        if text in {"exit", "quit"}:
            return
        try:
            print("აგენტი:", await agent.send(s, text))
            while s.pending:
                kind = s.pending["kind"]
                yes = input(f"[დასტური: {kind}] დავადასტურო? (y/n): ").strip().lower() == "y"
                fn = {"intent": agent.approve_intent, "cart": agent.decide_cart, "payment": agent.decide_payment}[kind]
                print("აგენტი:", await fn(s, yes))
        except anthropic.AuthenticationError:
            print(AUTH_FAILED_KA)
            sys.exit(1)
        except TypeError as e:
            if "authentication" in str(e).lower():
                print(NO_KEY_KA)
                sys.exit(1)
            raise
        except httpx.ConnectError as e:
            print(f"❌ სერვისს ვერ დავუკავშირდი ({e}). გაშვებულია scripts\\run_all.ps1 / scripts/run_all.sh?")


if __name__ == "__main__":
    asyncio.run(main())
