"""კანონიკური JSON, SHA-256 ჰეში და HMAC-SHA256 ხელმოწერა (კონტრაქტები v0.2).

წესები:
- ჰეში და ხელმოწერა არ ფარავს ზედა დონის `signature` და `state` ველებს. `state` ცვალებადია
  (სტატუსი), ამიტომ მისი ცვლილება ხელმოწერას არ არღვევს; ხელმოწერილი ნაწილი აღარ იცვლება.
- კანონიკური = sort_keys, ჰარების გარეშე, UTF-8 (ensure_ascii=False). სტრიქონებისთვის, მთელი
  რიცხვებისთვის, bool-ისა და null-ისთვის ეს RFC 8785-ს (JCS) ემთხვევა. float-ებში (მაგ. risk_score)
  განსხვავება მხოლოდ ექსპონენციალურ ფორმატშია; ეს არ გვაწუხებს, რადგან ხელმოწერას მხოლოდ მფლობელი
  ამოწმებს და ყველა სერვისი ერთ common/ პაკეტს იყენებს. თანხა ყოველთვის მთელია (amount_minor).
"""
import base64
import hashlib
import hmac
import json
from typing import Any

UNSIGNED_FIELDS = ("signature", "state")


def canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def signed_part(doc: dict) -> dict:
    """დოკუმენტის ის ნაწილი, რასაც ჰეში და ხელმოწერა ფარავს."""
    return {k: v for k, v in doc.items() if k not in UNSIGNED_FIELDS}


def sha256_hash(obj: Any) -> str:
    """`sha256:<hex>` ფორმატი (intent_hash / cart_hash / quote_hash). dict-იდან signature და state გამოირიცხება."""
    if isinstance(obj, bytes):
        data = obj
    else:
        data = canonical_json(signed_part(obj) if isinstance(obj, dict) else obj)
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def hmac_sign(doc: dict, key: bytes, kid: str) -> dict:
    """აბრუნებს signature ობიექტს: {"alg": "HS256", "kid": ..., "value": base64url}."""
    mac = hmac.new(key, canonical_json(signed_part(doc)), hashlib.sha256).digest()
    return {"alg": "HS256", "kid": kid, "value": _b64url(mac)}


def hmac_verify(doc: dict, keys: dict[str, bytes]) -> bool:
    """keys = {kid: key}. ამოწმებს alg-ს, kid-ს და მნიშვნელობას constant-time შედარებით."""
    sig = doc.get("signature")
    if not isinstance(sig, dict) or sig.get("alg") != "HS256":
        return False
    key = keys.get(sig.get("kid", ""))
    if key is None or not isinstance(sig.get("value"), str):
        return False
    expected = hmac_sign(doc, key, sig["kid"])["value"]
    return hmac.compare_digest(expected, sig["value"])
