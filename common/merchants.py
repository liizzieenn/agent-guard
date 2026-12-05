"""მაღაზიების რეესტრი: ის მაღაზიები, რომლებთანაც ინტეგრაცია გვაქვს (MCP სერვერი). id → სახელი, საიტი, პორტი.

სანდო სერვისები (Mandate service, Firewall) მაღაზიის სახელს აქედან იღებენ და არა აგენტისგან.
Mandate service მანდატში მხოლოდ აქ ჩამოთვლილ მაღაზიებს უშვებს (MERCHANT_UNKNOWN).

რომელს ენდობა კონკრეტული მომხმარებელი, ეს UI-ის ბაზაშია (ui/stores.py). default_trusted: ახალ მომხმარებელს
თავიდანვე სანდოებში აქვს; დანარჩენს აგენტი „იპოვის" და შესთავაზებს (discover_stores → suggest_store).
საიტები გამოგონილია (.test დომენი რეზერვირებულია და რეალურ საიტს არ ემთხვევა).
"""
from common.config import env

# გადახდის გზები: card_prepaid (ბარათით წინასწარ, TBC), card_on_delivery (ბარათით კურიერთან),
# cash_on_delivery (ნაღდით კურიერთან). თითო მაღაზიას განსხვავებული ნაკრები აქვს, რომ ფილტრი დემოზე ჩანდეს.
PAYMENT_METHODS_KA = {
    "card_prepaid": "ბარათით წინასწარ",
    "card_on_delivery": "ბარათით კურიერთან",
    "cash_on_delivery": "ნაღდით კურიერთან",
}

MERCHANTS: dict[str, dict] = {
    "store_a": {"name_ka": "პატარა მთა", "website": "patara-mta.test", "port": 8101,
                "url_env": "STORE_A_MCP_URL", "default_trusted": True,
                "payment_methods": ["card_prepaid"]},
    "store_b": {"name_ka": "ბავშვთა სამყარო", "website": "bavshvta-samkaro.test", "port": 8102,
                "url_env": "STORE_B_MCP_URL", "default_trusted": True,
                "payment_methods": ["card_prepaid", "card_on_delivery", "cash_on_delivery"]},
    "store_c": {"name_ka": "კიდს აუთლეტი", "website": "kids-outlet.test", "port": 8103,
                "url_env": "STORE_C_MCP_URL", "default_trusted": False,
                "payment_methods": ["card_prepaid", "card_on_delivery"]},
}


def merchant_name(merchant_id: str) -> str:
    return MERCHANTS.get(merchant_id, {}).get("name_ka", merchant_id)


def merchant_website(merchant_id: str) -> str:
    return MERCHANTS.get(merchant_id, {}).get("website", "")


def payment_methods(merchant_id: str) -> list[str]:
    return list(MERCHANTS.get(merchant_id, {}).get("payment_methods", []))


def merchant_urls() -> dict[str, str]:
    return {mid: env(m["url_env"], f"http://127.0.0.1:{m['port']}/mcp") for mid, m in MERCHANTS.items()}
