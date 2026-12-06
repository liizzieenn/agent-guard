"""მაღაზიების რეესტრი: ის მაღაზიები, რომლებთანაც ინტეგრაცია გვაქვს (MCP სერვერი). id → სახელი, საიტი, პორტი.

სანდო სერვისები (Mandate service, Firewall) მაღაზიის სახელს აქედან იღებენ და არა აგენტისგან.
Mandate service მანდატში მხოლოდ აქ ჩამოთვლილ მაღაზიებს უშვებს (MERCHANT_UNKNOWN).

რომელს ენდობა კონკრეტული მომხმარებელი, ეს UI-ის ბაზაშია (ui/stores.py). default_trusted: ახალ მომხმარებელს
თავიდანვე სანდოებში აქვს; დანარჩენს აგენტი „იპოვის" და შესთავაზებს (discover_stores → suggest_store).
საიტები გამოგონილია (.test დომენი რეზერვირებულია და რეალურ საიტს არ ემთხვევა).

store_main („ყველაფერი", ანრის my-store/) ნამდვილი, ცალკე მომუშავე მაღაზიაა თავისი ბაზით და ანგარიშებით:
  checkout="merchant"   შეკვეთასა და ბარათით გადახდას მაღაზია თავად ამუშავებს (მისი ბანკის გვერდი), ჩვენი
                        payment adapter მხოლოდ Firewall-ის allow-ის შემდეგ აგზავნის შეკვეთას (payment_adapter/store_checkout.py)
  needs_account=True    მომხმარებელს ამ მაღაზიაში თავისი ანგარიში უნდა ჰქონდეს დაკავშირებული (ui/store_accounts.py)
  site_env              მაღაზიის საიტის მისამართი; MCP connector (merchants/my_store.py) მის API-ს მიმართავს
"""
from urllib.parse import urlsplit

from common.config import env

# გადახდის გზები: card_prepaid (ბარათით წინასწარ, TBC), card_on_delivery (ბარათით კურიერთან),
# cash_on_delivery (ნაღდით კურიერთან). თითო მაღაზიას განსხვავებული ნაკრები აქვს, რომ ფილტრი დემოზე ჩანდეს.
PAYMENT_METHODS_KA = {
    "card_prepaid": "ბარათით წინასწარ",
    "solana_devnet": "Solana Devnet (საცდელი SOL)",
    "card_on_delivery": "ბარათით კურიერთან",
    "cash_on_delivery": "ნაღდით კურიერთან",
}

MERCHANTS: dict[str, dict] = {
    "store_a": {"name_ka": "პატარა მთა", "website": "patara-mta.test", "port": 8101,
                "url_env": "STORE_A_MCP_URL", "default_trusted": True, "payee_account": "MRC-A-0001",
                "payment_methods": ["card_prepaid"]},
    "store_b": {"name_ka": "ბავშვთა სამყარო", "website": "bavshvta-samkaro.test", "port": 8102,
                "url_env": "STORE_B_MCP_URL", "default_trusted": True, "payee_account": "MRC-B-0002",
                "payment_methods": ["card_prepaid", "card_on_delivery", "cash_on_delivery"]},
    "store_c": {"name_ka": "კიდს აუთლეტი", "website": "kids-outlet.test", "port": 8103,
                "url_env": "STORE_C_MCP_URL", "default_trusted": False, "payee_account": "MRC-C-0003",
                "payment_methods": ["card_prepaid", "card_on_delivery"]},
    "store_main": {"name_ka": "ყველაფერი", "website": "127.0.0.1:8000", "port": 8104,
                   "url_env": "STORE_MAIN_MCP_URL", "default_trusted": True,
                   "payment_methods": ["card_prepaid", "cash_on_delivery"],
                   "checkout": "merchant", "needs_account": True,
                   "site_env": "MY_STORE_URL", "site_url": "http://127.0.0.1:8000",
                   "invoice_path": "/api/orders/{order_id}/invoice", "order_path": "/api/orders/{order_id}"},
}


def merchant_name(merchant_id: str) -> str:
    return MERCHANTS.get(merchant_id, {}).get("name_ka", merchant_id)


def merchant_website(merchant_id: str) -> str:
    return MERCHANTS.get(merchant_id, {}).get("website", "")


def solana_store_demo_enabled() -> bool:
    """Explicit opt-in for the primary local storefront with mock adapters."""
    return (env("STORE_SOLANA_CHECKOUT", "0") == "1"
            and site_url("store_main") == "http://127.0.0.1:8000"
            and env("STORE_SOLANA_PRIMARY", "0") == "1"
            and (env("PAYMENT_MODE", "").strip() or "mock") == "mock"  # .env.example: PAYMENT_MODE= (ცარიელი) = mock
            and env("TBC_MODE", "") == "mock"
            and bool(env("SOLANA_WALLET_STORE_MAIN", "").strip()))


def personal_devnet_wallet_required() -> bool:
    return solana_store_demo_enabled() and site_url("store_main") == "http://127.0.0.1:8000"


def ready_demo_payer() -> str | None:
    """Public address of the optional pre-existing backend Devnet signer, never a seed."""
    if not personal_devnet_wallet_required():
        return None
    from solders.pubkey import Pubkey
    try:
        return str(Pubkey.from_string(env("SOLANA_DEMO_PAYER_WALLET", "").strip()))
    except ValueError:
        return None


def payment_methods(merchant_id: str) -> list[str]:
    base = list(MERCHANTS.get(merchant_id, {}).get("payment_methods", []))
    return base + ["solana_devnet"] if merchant_id == "store_main" and solana_store_demo_enabled() else base


def payee_account(merchant_id: str) -> str | None:
    """მაღაზიის რეგისტრირებული ანგარიში (KYC-ის შემდეგ ბანკთან შეთანხმებული). Firewall მხოლოდ მას უშვებს."""
    return MERCHANTS.get(merchant_id, {}).get("payee_account")


def solana_wallet(merchant_id: str) -> str | None:
    """მაღაზიის რეგისტრირებული Solana devnet საფულე (PAYMENT_MODE=solana). ერთადერთი მისამართი, სადაც
    adapter თანხას აგზავნის და რასაც Firewall ადარებს quote-ის payee_wallet-ს (PAYEE_MISMATCH).
    წყარო: SOLANA_WALLET_STORE_A და ა.შ. .env-ში, ან .solana/keys/store_a.json (python -m payment_adapter.solana_setup).
    checkout="merchant" მაღაზიას (საკუთარი ბანკი) devnet საფულე არ აქვს."""
    m = MERCHANTS.get(merchant_id)
    if not m or (m.get("checkout") == "merchant" and not (merchant_id == "store_main" and solana_store_demo_enabled())):
        return None
    try:
        from common.solana import wallet_address
    except ImportError:  # solders არ არის დაყენებული: Solana რეჟიმი გამორთულია
        return None
    return wallet_address(merchant_id)


def merchant_urls() -> dict[str, str]:
    return {mid: env(m["url_env"], f"http://127.0.0.1:{m['port']}/mcp") for mid, m in MERCHANTS.items()}


def merchant_checkout(merchant_id: str) -> str:
    """agent_guard: ფულს ჩვენი adapter ჭრის (TBC hold). merchant: შეკვეთასა და გადახდას მაღაზია ამუშავებს."""
    return MERCHANTS.get(merchant_id, {}).get("checkout", "agent_guard")


def needs_account(merchant_id: str) -> bool:
    return bool(MERCHANTS.get(merchant_id, {}).get("needs_account"))


def site_url(merchant_id: str) -> str:
    """ნამდვილი მაღაზიის საიტი (checkout=merchant), მაგ. http://127.0.0.1:8000."""
    m = MERCHANTS.get(merchant_id, {})
    url = env(m["site_env"], m["site_url"]).rstrip("/") if m.get("site_env") else ""
    # Normalize just this known local alias, not arbitrary hosts, ports or URLs.
    if merchant_id == "store_main" and url == "http://localhost:8000":
        return "http://127.0.0.1:8000"
    return url


def public_site_url(merchant_id: str) -> str:
    """მაღაზიის მისამართი ბრაუზერისთვის (ბმულები, ფოტოები, შესვლა). Cloudflare-ზე STORE_PUBLIC_URL
    (https://<host>/yvelaferi), ლოკალურად იგივე, რაც site_url."""
    if merchant_id == "store_main" and env("STORE_PUBLIC_URL", "").strip():
        return env("STORE_PUBLIC_URL", "").strip().rstrip("/")
    return site_url(merchant_id)


JURY_MERCHANT = "store_main"
JURY_CHECKOUT_MESSAGE = "ამ შეთავაზების შეკვეთა აქედან შეუძლებელია; მისი ნახვა მხოლოდ შედარებისთვის შეგიძლიათ."


def jury_mode() -> bool:
    return env("AGENT_GUARD_JURY_MODE", "0") != "0"


def checkout_allowed(merchant_id: str) -> bool:
    if not jury_mode():
        return True
    if merchant_id != JURY_MERCHANT:
        return False
    try:
        target = urlsplit(site_url(merchant_id))
        return (target.scheme in {"http", "https"} and target.hostname in {"127.0.0.1", "::1", "localhost"}
                and target.username is None and target.password is None)
    except ValueError:
        return False


def order_endpoint(merchant_id: str, capability: str, order_id: int) -> str | None:
    """Explicit registered capabilities only: never guess an endpoint or use a product-supplied URL."""
    if capability not in {"invoice_path", "order_path"} or type(order_id) is not int or order_id < 1:
        return None
    pattern = MERCHANTS.get(merchant_id, {}).get(capability)
    return pattern.format(order_id=order_id) if isinstance(pattern, str) else None
