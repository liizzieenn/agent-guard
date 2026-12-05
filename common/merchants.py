"""მაღაზიების რეესტრი: ის მაღაზიები, რომლებთანაც ინტეგრაცია გვაქვს (MCP სერვერი). id → სახელი, საიტი, პორტი.

სანდო სერვისები (Mandate service, Firewall) მაღაზიის სახელს აქედან იღებენ და არა აგენტისგან.
Mandate service მანდატში მხოლოდ აქ ჩამოთვლილ მაღაზიებს უშვებს (MERCHANT_UNKNOWN).

რომელს ენდობა კონკრეტული მომხმარებელი, ეს UI-ის ბაზაშია (ui/stores.py). default_trusted: ახალ მომხმარებელს
თავიდანვე სანდოებში აქვს; დანარჩენს აგენტი „იპოვის" და შესთავაზებს (discover_stores → suggest_store).
საიტები გამოგონილია (.test დომენი რეზერვირებულია და რეალურ საიტს არ ემთხვევა).
"""
from common.config import env

MERCHANTS: dict[str, dict] = {
    "store_a": {"name_ka": "პატარა მთა", "website": "patara-mta.test", "port": 8101,
                "url_env": "STORE_A_MCP_URL", "default_trusted": True},
    "store_b": {"name_ka": "ბავშვთა სამყარო", "website": "bavshvta-samkaro.test", "port": 8102,
                "url_env": "STORE_B_MCP_URL", "default_trusted": True},
    "store_c": {"name_ka": "კიდს აუთლეტი", "website": "kids-outlet.test", "port": 8103,
                "url_env": "STORE_C_MCP_URL", "default_trusted": False},
}


def merchant_name(merchant_id: str) -> str:
    return MERCHANTS.get(merchant_id, {}).get("name_ka", merchant_id)


def merchant_website(merchant_id: str) -> str:
    return MERCHANTS.get(merchant_id, {}).get("website", "")


def merchant_urls() -> dict[str, str]:
    return {mid: env(m["url_env"], f"http://127.0.0.1:{m['port']}/mcp") for mid, m in MERCHANTS.items()}
