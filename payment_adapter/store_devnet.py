"""The merchant verifies a Solana Devnet transfer for an already authorized order."""
import base64

from common.merchants import ready_demo_payer, solana_store_demo_enabled, solana_wallet
from common.solana import SolanaRpc, build_tx, load_keypair, minor_to_lamports

from .store_checkout import CheckoutError, StoreOrder

MAX_DEMO_LAMPORTS = 100_000_000  # 0.1 SOL, isolated Devnet only


def checked_terms(order: StoreOrder, signed_minor: int) -> tuple[str, int, str]:
    details = order.solana or {}
    wallet, lamports, memo = details.get("wallet"), details.get("lamports"), details.get("memo")
    if (not solana_store_demo_enabled() or not wallet or wallet != solana_wallet("store_main")
            or details.get("network") != "devnet" or details.get("signature")
            or order.total_minor != signed_minor or order.payment_status != "pending"
            or type(lamports) is not int or not 0 < lamports <= MAX_DEMO_LAMPORTS
            or lamports != minor_to_lamports(signed_minor) or memo != f"yvelaferi:order:{order.number}"):
        raise CheckoutError("DEVNET_TERMS_MISMATCH", "მაღაზიის Devnet თანხა ან მიმღები მანდატს არ ემთხვევა.")
    return wallet, lamports, memo


def sign_devnet(wallet: str, lamports: int, memo: str):
    """Validate the genesis before signing; persist the known signature before broadcast."""
    rpc = SolanaRpc()
    rpc.ensure_devnet()
    payer = load_keypair("payer")
    if payer is None or str(payer.pubkey()) == wallet:
        raise CheckoutError("DEVNET_PAYER_MISSING", "საცდელი გადამხდელის საფულე არ არის გამართული.")
    expected = ready_demo_payer()
    if expected and str(payer.pubkey()) != expected:
        raise CheckoutError("DEVNET_PAYER_MISSING", "დემოს გამზადებული საფულე კონფიგურაციას არ ემთხვევა.")
    tx = build_tx(payer, rpc.blockhash(), to=wallet, lamports=lamports, memo=memo)
    encoded_message = base64.b64encode(tx.message_data()).decode("ascii")
    fee = rpc.call("getFeeForMessage", encoded_message, {"commitment": "confirmed"})["value"]
    if type(fee) is not int or fee < 0:
        raise CheckoutError("DEVNET_FEE_UNKNOWN", "Devnet-ის საკომისიო ვერ დადასტურდა.")
    balance = rpc.balance(str(payer.pubkey()))
    required = lamports + fee
    if balance < required:
        def sol(amount: int) -> str:
            whole, fraction = divmod(amount, 1_000_000_000)
            return f"{whole}.{fraction:09d}".rstrip("0").rstrip(".")
        raise CheckoutError("DEVNET_INSUFFICIENT_FUNDS",
                            f"საცდელ Solana საფულეში თანხა არ კმარა. გაქვთ {sol(balance)} SOL; "
                            f"საკომისიოს ჩათვლით საჭიროა {sol(required)} SOL. გადახდა არ გაგზავნილა.")
    return rpc, str(tx.signatures[0]), base64.b64encode(bytes(tx)).decode("ascii")


def broadcast_devnet(rpc: SolanaRpc, signature: str, raw: str) -> None:
    signature_returned = rpc.call("sendTransaction", raw, {"encoding": "base64", "preflightCommitment": "confirmed"})
    if signature_returned != signature:
        raise CheckoutError("DEVNET_UNCERTAIN", "Devnet-ის პასუხი ვერ დადასტურდა. გადაამოწმეთ იგივე ტრანზაქცია.")
