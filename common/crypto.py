"""კანონიკური JSON, SHA-256 ჰეში და HMAC-SHA256 ხელმოწერა.

წესი (contracts/README.md): ხელს ვაწერთ კანონიკურ JSON-ს `signature` ველის გარეშე.
კანონიკური = sort_keys, მძიმეებს შორის ჰარის გარეშე, UTF-8 (ensure_ascii=False).
"""
import base64
import hashlib
import hmac
import json
from typing import Any


def canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hash(obj: Any) -> str:
    """`sha256:<hex>` ფორმატი, როგორც intent_hash / cart_hash / quote_hash."""
    data = obj if isinstance(obj, bytes) else canonical_json(obj)
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unsigned(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k != "signature"}


def hmac_sign(doc: dict, key: bytes, kid: str) -> dict:
    """აბრუნებს signature ობიექტს: {"alg": "HS256", "kid": ..., "value": base64url}."""
    mac = hmac.new(key, canonical_json(_unsigned(doc)), hashlib.sha256).digest()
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
