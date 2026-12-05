"""TBC Checkout-ის გასაღების შემოწმება: python -m payment_adapter.tbc_check

მხოლოდ access-token-ს ითხოვს (POST /v1/tpay/access-token). გადახდას არ ქმნის და ფულს არ ეხება.
ამოწმებს მხოლოდ სატესტო მისამართს (TBC_BASE_URL, ნაგულისხმევად https://test-api.tbcbank.ge).

TBC-ის პასუხის მიხედვით:
  401 → API Key არასწორია (ან აპს E-Commerce პროდუქტი არ აქვს მიბმული)
  400 → API Key მიღებულია, client_id/client_secret არასწორია ან არ არის
  200 → ყველაფერი სწორია, ტოკენი მივიღეთ
"""
from __future__ import annotations

import sys

import httpx

from common import config

DEFAULT_BASE = "https://test-api.tbcbank.ge"


def _mask(value: str) -> str:
    return "(ცარიელი)" if not value else f"{value[:3]}…{value[-2:]} ({len(value)} სიმბოლო)"


def check(base_url: str, api_key: str, client_id: str, client_secret: str,
          http: httpx.Client | None = None) -> tuple[bool, str]:
    """→ (ok, ქართული განმარტება). ok=True მხოლოდ მაშინ, როცა ტოკენი მივიღეთ."""
    if "test-api" not in base_url and not base_url.startswith("http://"):
        return False, ("TBC_BASE_URL სატესტო მისამართი არ არის. ჰაკათონის წესით ნამდვილი API (api.tbcbank.ge) "
                       f"აკრძალულია. ჩაწერე TBC_BASE_URL={DEFAULT_BASE}")
    if not api_key:
        return False, "TBC_API_KEY ცარიელია. ჩასვი myapps.tbcbank.ge-ს აპის API Key .env-ში."
    has_merchant = bool(client_id and client_secret)
    form = {"client_id": client_id or "agent-guard-check", "client_secret": client_secret or "agent-guard-check"}
    client = http or httpx.Client(base_url=base_url, timeout=15.0)
    try:
        r = client.post("/v1/tpay/access-token", headers={"apikey": api_key}, data=form)
    except httpx.HTTPError as exc:
        return False, (f"{base_url}-თან კავშირი ვერ დამყარდა ({type(exc).__name__}). შეამოწმე ინტერნეტი "
                       "და TBC_BASE_URL. თუ მისამართი არ არსებობს, TBC Checkout-ს ამ გარემოში sandbox არ აქვს.")
    body = r.text[:300]
    if r.status_code == 200:
        try:
            data = r.json()
        except ValueError:
            data = {}
        if data.get("access_token"):
            if not has_merchant:  # ტექნიკურად არ უნდა მოხდეს, მაგრამ ცრუ client-ით „წარმატება" არ დავწეროთ
                return False, "TBC-მ ცრუ client_id-ზე ტოკენი დააბრუნა. ეს მოულოდნელია, პასუხი: " + body
            ttl = data.get("expires_in", "?")
            return True, f"✅ ტოკენი მივიღეთ (ვადა {ttl} წმ). შეგიძლია .env-ში ჩაწერო TBC_MODE=sandbox."
        return False, f"TBC-მ 200 დააბრუნა, მაგრამ access_token არ არის: {body}"
    if r.status_code == 401:
        return False, ("❌ API Key არ მიიღო (401). შეამოწმე, რომ TBC_API_KEY-ში აპის API Key ჩასვი (არა Secret), "
                       "ზედმეტი სივრცის გარეშე, და აპს TBC E-Commerce პროდუქტი აქვს მიბმული. პასუხი: " + body)
    if r.status_code == 400:
        if has_merchant:
            return False, ("⚠️ API Key მიღებულია, მაგრამ client_id/client_secret არასწორია (400). "
                           "შეამოწმე ecom.tbcpayments.ge → საიტების მართვა. პასუხი: " + body)
        return False, ("✅ API Key მუშაობს (TBC-მ ის მიიღო). ⚠️ client_id/client_secret ცარიელია, ამიტომ ტოკენი "
                       "ვერ მივიღეთ. ისინი მერჩანტის კაბინეტიდან მოდის (ecom.tbcpayments.ge). მანამდე TBC_MODE=mock დატოვე.")
    if r.status_code == 404:
        return False, f"❌ {base_url}-ზე TBC Checkout-ის access-token ენდპოინტი ვერ მოიძებნა (404). პასუხი: {body}"
    return False, f"❌ მოულოდნელი პასუხი {r.status_code}: {body}"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # Windows-ის კონსოლი
    except (AttributeError, ValueError):  # pragma: no cover
        pass
    base = config.env("TBC_BASE_URL", DEFAULT_BASE).rstrip("/")
    key, cid, secret = (config.env(n, "").strip() for n in ("TBC_API_KEY", "TBC_CLIENT_ID", "TBC_CLIENT_SECRET"))
    print("TBC Checkout შემოწმება (მხოლოდ ავტორიზაცია, გადახდა არ იქმნება)")
    print(f"  TBC_MODE          = {config.env('TBC_MODE', 'mock')}")
    print(f"  TBC_BASE_URL      = {base}")
    print(f"  TBC_API_KEY       = {_mask(key)}")
    print(f"  TBC_CLIENT_ID     = {_mask(cid)}")
    print(f"  TBC_CLIENT_SECRET = {_mask(secret)}")
    ok, msg = check(base, key, cid, secret)
    print()
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
