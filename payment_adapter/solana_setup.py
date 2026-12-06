"""Solana devnet-ის მომზადება PAYMENT_MODE=solana-სთვის. მხოლოდ devnet, რეალური ფული არ მონაწილეობს.

    python -m payment_adapter.solana_setup            გასაღებები (.solana/keys/) + მისამართები + ბალანსები
    python -m payment_adapter.solana_setup --airdrop  + devnet SOL payer-სა და operator-ზე (faucet-ის ლიმიტით)
    python -m payment_adapter.solana_setup --ping     + ერთი memo ტრანზაქცია (devnet-ის შემოწმება, explorer ბმული)

devnet RPC-ის airdrop ხშირად დახურულია: შეავსეთ მხოლოდ payer https://faucet.solana.com-ზე (Devnet), დანარჩენ
საფულეებს (operator, მაღაზიები) საკომისიოსთვის სკრიპტი თავად უგზავნის payer-იდან.
"""
from __future__ import annotations

import argparse
import sys

from common import solana as sol
from common.merchants import MERCHANTS, solana_wallet

WALLETS = ["payer", "operator"] + [m for m, v in MERCHANTS.items() if v.get("checkout") != "merchant"]
ROLES = {"payer": "customer / agent wallet (pays)", "operator": "Agent Guard operator (audit anchors)"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Agent Guard: Solana devnet wallets")
    ap.add_argument("--airdrop", action="store_true", help="request devnet SOL for payer and operator")
    ap.add_argument("--sol", type=float, default=1.0, help="airdrop amount per wallet (default 1 SOL)")
    ap.add_argument("--ping", action="store_true", help="send one memo tx from operator and print explorer link")
    args = ap.parse_args(argv)

    print(f"keys dir: {sol.keys_dir()}  (gitignored, devnet only)")
    for name in WALLETS:
        sol.ensure_keypair(name)
    rpc = sol.SolanaRpc()
    try:
        rpc.ensure_devnet()
    except (sol.SolanaError, ValueError) as exc:
        print(f"[!] devnet RPC unavailable: {exc}. Keys created; run again when online.")
        rpc = None

    for name in WALLETS:
        addr = sol.wallet_address(name)
        bal = ""
        if rpc is not None:
            try:
                bal = f"{rpc.balance(addr) / sol.LAMPORTS_PER_SOL:.4f} SOL"
            except sol.SolanaError as exc:
                bal = f"? ({exc})"
        print(f"  {name:9} {addr}  {bal}  {ROLES.get(name, 'merchant ' + MERCHANTS.get(name, {}).get('website', ''))}")

    if args.airdrop and rpc is not None:
        for name in ("payer", "operator"):
            addr = sol.wallet_address(name)
            try:
                sig = rpc.airdrop(addr, int(args.sol * sol.LAMPORTS_PER_SOL))
                print(f"  airdrop {name}: {rpc.wait(sig, 40.0)}  {sol.explorer_tx(sig)}")
            except sol.SolanaError as exc:
                print(f"  airdrop {name} failed ({exc}). Use https://faucet.solana.com (Devnet) for {addr}")

    if rpc is not None:  # payer-იდან: operator-ს memo-ებისთვის, მაღაზიებს refund-ის საკომისიოსთვის
        payer = sol.load_keypair("payer")
        if rpc.balance(str(payer.pubkey())) < 50_000_000:
            print(f"\n[!] payer has < 0.05 SOL. Get devnet SOL at https://faucet.solana.com (network: Devnet)\n"
                  f"    address: {payer.pubkey()}\n    then run this command again.")
            return 1
        for name, want in [("operator", 20_000_000)] + [(n, 5_000_000) for n in WALLETS[2:]]:
            addr = sol.wallet_address(name)
            try:
                if rpc.balance(addr) < want // 2:
                    sig = rpc.send(payer, to=addr, lamports=want, memo=f"agentguard:v1:fee-topup:{name}")
                    print(f"  top-up {name}: {rpc.wait(sig, 40.0)}  {sol.explorer_tx(sig)}")
            except sol.SolanaError as exc:
                print(f"  top-up {name} failed ({exc})")

        # ნამდვილი მაღაზია („ყველაფერი"): გასაღები მაღაზიასთანაა, რეესტრში მხოლოდ მისამართი (.env)
        main_wallet = solana_wallet("store_main")
        if main_wallet:
            try:
                if rpc.balance(main_wallet) < 2_500_000:
                    sig = rpc.send(payer, to=main_wallet, lamports=5_000_000, memo="agentguard:v1:fee-topup:store_main")
                    print(f"  top-up store_main: {rpc.wait(sig, 40.0)}  {sol.explorer_tx(sig)}")
                else:
                    print(f"  store_main {main_wallet}  {rpc.balance(main_wallet) / sol.LAMPORTS_PER_SOL:.4f} SOL")
            except sol.SolanaError as exc:
                print(f"  top-up store_main failed ({exc})")
        else:
            print("  store_main: SOLANA_WALLET_STORE_MAIN არ არის .env-ში (მისამართი მაღაზიის ადმინში ჩანს)")

    if args.ping and rpc is not None:
        op = sol.load_keypair("operator")
        try:
            sig = rpc.send(op, memo="agentguard:v1:ping")
            print(f"  ping: {rpc.wait(sig, 40.0)}  {sol.explorer_tx(sig)}")
        except sol.SolanaError as exc:
            print(f"  ping failed ({exc}). Operator needs devnet SOL (--airdrop).")

    print("\nNext: set PAYMENT_MODE=solana in .env and restart the services (scripts/run_all.ps1).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
