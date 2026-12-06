"""Run the isolated pen demo through ShoppingAgent, signed mandates, Firewall, and the actual shop.

The smoke-test model is scripted to isolate payment behavior; the parallel browser
app uses the usual model and the same checkout tools.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx


def configure(run: Path) -> None:
    if not (run / "store-data" / "store.sqlite3").is_file() or not (run / "my-store" / "server").is_dir():
        raise SystemExit("Run the isolated Solana demo launcher first.")
    with httpx.Client(base_url="http://localhost:8800", timeout=5, trust_env=False) as shop:
        settings = shop.get("/api/solana").raise_for_status().json()
    if settings.get("network") != "devnet" or not settings.get("enabled") or settings.get("lamports_per_gel") != 100000:
        raise SystemExit("Isolated store did not advertise the expected Devnet settings.")
    os.environ.update(STORE_SOLANA_CHECKOUT="1", AGENT_GUARD_JURY_MODE="1", TBC_MODE="mock", PAYMENT_MODE="mock",
                      MY_STORE_URL="http://localhost:8800",
                      SOLANA_WALLET_STORE_MAIN=settings["wallet"],
                      AGENT_GUARD_DB=str(run / "ui-data" / "agent_guard.sqlite3"))


async def run_case(token, agent, *, limit: int, address: dict) -> tuple[str, dict]:
    from agent.loop import Session

    s = Session(user_id="devnet_smoke", store_accounts={"store_main": token})
    result = await agent.send(s, "მაჩვენე კალამი")
    pen = next(p for p in s.recommendations if p["title_ka"] == "კალამი")
    assert pen["amount_minor"] == 300
    await agent.select_recommendation(s, pen["merchant_id"], pen["sku"])
    agent._checkout_details(s, "store_main", pen["sku"], {"max_total_gel": limit})
    await agent.submit_checkout_details(s, {"form_id": s.pending["form_id"], "new_address": address,
                                            "quantity": 1, "max_total_gel": limit, "payment_method": "solana_devnet"})
    transcript = await agent.approve_intent(s, True)
    pending = s.pending or {}
    if pending.get("kind") == "solana_quote":
        transcript = await agent.confirm_devnet_quote(s, True, pending["quote_id"])
    receipt = s.payment or (s.pending or {}).get("payment") or next(
        (e for e in reversed(s.events) if e.get("kind") == "devnet_payment_result"), {})
    return transcript, receipt


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--execute-test", action="store_true", help="authorize one 0.0008 Devnet SOL test")
    args = parser.parse_args()
    configure(args.run_dir.resolve())
    from agent.clients import Guard, Merchants
    from agent.loop import ShoppingAgent

    identifier, password = f"smoke-{uuid4().hex[:10]}@agentguard.test", f"Smoke-{uuid4().hex}"
    with httpx.Client(base_url="http://localhost:8800", timeout=10, trust_env=False) as shop:
        response = shop.post("/api/auth/register", json={"name": "Devnet Demo", "identifier": identifier,
                                                         "password": password}).raise_for_status()
        token = response.cookies.get("store_session")
    assert token is not None
    guard = Guard(httpx.Client(base_url="http://127.0.0.1:8801", timeout=30),
                  httpx.Client(base_url="http://127.0.0.1:8802", timeout=20),
                  httpx.Client(base_url="http://127.0.0.1:8803", timeout=45))
    agent = ShoppingAgent(guard, Merchants({"store_main": "http://127.0.0.1:8814/mcp"}), checkout_forms=True,
                          llm=SimpleNamespace())
    address = {"recipient_ka": "Devnet Demo", "phone": "555000012", "city": "თბილისი",
               "address_ka": "საცდელი ქუჩა 1"}

    def planner(_prompt, messages, _tools):
        content = messages[-1]["content"]
        def call(name, **values):
            return SimpleNamespace(stop_reason="tool_use", content=[
                SimpleNamespace(type="tool_use", name=name, id=f"demo_{name}", input=values)
            ])
        if isinstance(content, str):
            return call("create_quote", merchant_id="store_main", sku="MS-6", quantity=1)
        last = json.loads(content[0]["content"])
        if "quote_id" in last:
            return call("request_cart_mandate", quote_id=last["quote_id"])
        if last.get("status") == "signed":
            return call("request_payment", cart_id=last["cart_id"])
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="გადახდის შედეგი")])

    agent.llm = planner
    transcript, blocked = await run_case(token, agent, limit=3, address=address)
    assert not blocked and "8 ₾" in transcript and "გადახდა არ გაგზავნილა" in transcript, transcript
    print(json.dumps({"blocked": True, "limit_gel": 3, "quoted_gel": 8, "sent_transaction": False}))
    if not args.execute_test:
        return
    _, paid = await run_case(token, agent, limit=8, address=address)
    proof = (paid.get("provider") or {}).get("chain") or {}
    if paid.get("status") != "captured":
        print(json.dumps({"status": paid.get("status"), "payment_id": paid.get("payment_id"),
                          "explorer_url": proof.get("explorer_url"), "decline": paid.get("decline")}))
        raise SystemExit(2)
    assert paid["amount"]["amount_minor"] == 800 and proof["lamports"] == 800000
    assert proof["network"] == "devnet" and proof["status"] == "verified_by_store"
    print(json.dumps({"status": "captured", "order": paid["order_id"], "total_gel": 8,
                      "lamports": proof["lamports"], "payment_mandate": paid["payment_mandate_id"],
                      "explorer_url": proof["explorer_url"], "store_verified": True}))


if __name__ == "__main__":
    asyncio.run(main())
