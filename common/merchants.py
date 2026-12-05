"""მაღაზიების რეესტრი: id → სახელი, პორტი, MCP მისამართი.

სანდო სერვისები (Mandate service, Firewall) მაღაზიის სახელს აქედან იღებენ და არა აგენტისგან.
"""
from common.config import env

MERCHANTS: dict[str, dict] = {
    "store_a": {"name_ka": "პატარა მთა", "port": 8101, "url_env": "STORE_A_MCP_URL"},
    "store_b": {"name_ka": "ბავშვთა სამყარო", "port": 8102, "url_env": "STORE_B_MCP_URL"},
}


def merchant_name(merchant_id: str) -> str:
    return MERCHANTS.get(merchant_id, {}).get("name_ka", merchant_id)


def merchant_urls() -> dict[str, str]:
    return {mid: env(m["url_env"], f"http://127.0.0.1:{m['port']}/mcp") for mid, m in MERCHANTS.items()}
