"""ტერმინალიდან საცდელი გაშვება (სერვისები უნდა მუშაობდეს: scripts/run_all.sh ან scripts\\run_all.ps1).

python -m agent.cli
"""
import asyncio

import httpx

from common.config import env

from .clients import Guard, Merchants
from .loop import Session, ShoppingAgent


def build_agent() -> ShoppingAgent:
    guard = Guard(httpx.Client(base_url=env("MANDATE_URL", "http://127.0.0.1:8001")),
                  httpx.Client(base_url=env("FIREWALL_URL", "http://127.0.0.1:8002")),
                  httpx.Client(base_url=env("PAYMENT_URL", "http://127.0.0.1:8003")))
    merchants = Merchants({"store_a": env("STORE_A_MCP_URL", "http://127.0.0.1:8101/mcp"),
                           "store_b": env("STORE_B_MCP_URL", "http://127.0.0.1:8102/mcp")},
                          names={"store_a": "პატარა მთა", "store_b": "ზამთრის ბაზა"})
    return ShoppingAgent(guard, merchants)


async def main() -> None:
    agent, s = build_agent(), Session()
    print("Agent Guard 🛡️  (გასასვლელად: exit)")
    while True:
        text = input("\nთქვენ: ").strip()
        if text in {"exit", "quit"}:
            return
        print("აგენტი:", await agent.send(s, text))
        while s.pending:
            kind = s.pending["kind"]
            yes = input(f"[დასტური: {kind}] დავადასტურო? (y/n): ").strip().lower() == "y"
            fn = {"intent": agent.approve_intent, "cart": agent.decide_cart, "payment": agent.decide_payment}[kind]
            print("აგენტი:", await fn(s, yes))


if __name__ == "__main__":
    asyncio.run(main())
