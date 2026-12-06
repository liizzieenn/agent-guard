"""„ჩქარა“ (საჭმელი და ყავა) და Crypto Shop როგორც მაღაზიები Agent Guard-ში: შეთავაზებები, ფასი და შეკვეთა.

აგენტი მხოლოდ ეძებს (agent/service_catalogs.py). შეკვეთა იქმნება მხოლოდ მომხმარებლის დასტურით, შეკვეთის
ფანჯრიდან (ui/components/service_shop.py):
  ჩქარა        მომხმარებლის საკუთარი ანგარიშით (ბრაუზერის chqara_session cookie, ჩქარაში შესვლის შემდეგ);
               მიტანა 15%, გადახდა ნაღდით კურიერთან ან სატესტო ბარათით.
  Crypto Shop  სატესტო ბარათით; SOL შეიძლება მომხმარებლის მიბმულ Devnet საფულეზე გაიგზავნოს.
ბარათის მონაცემები პირდაპირ მაღაზიას მიდის: არც ბაზაში, არც ჩატში, არც LLM-თან.
"""
import math
import os
import re

import httpx

from .service_catalogs import _FOOD, _STOP, sources, symbols

CHQARA_COOKIE = "chqara_session"
CRYPTO_COOKIE = "crypto_session"
FOOD_KINDS = {"restaurant", "cafe", "bakery"}  # მხოლოდ საჭმელი და ყავა
_HEADERS = {"chqara": "ჩქარა · Delivery", "crypto": "Crypto Shop"}


class ServiceShopError(Exception):
    pass


def base(kind: str) -> str:
    """შიდა მისამართი (სერვერიდან სერვერზე)."""
    key = "delivery" if kind == "chqara" else kind
    return sources().get(key, ("", ""))[1]


def public_url(kind: str) -> str:
    """ბრაუზერისთვის: ლოკალურად იგივე, Cloudflare-ზე /chqara ან /crypto (გაშვების სკრიპტი აწვდის)."""
    variable = "CHQARA_PUBLIC_URL" if kind == "chqara" else "CRYPTO_PUBLIC_URL"
    return (os.getenv(variable) or base(kind)).rstrip("/")


def reply_kind(text: str) -> str | None:
    """რომელი მაღაზიის ძებნის პასუხია (agent/service_catalogs.lookup-ის სათაური)."""
    head = text.strip().split("\n", 1)[0]
    for kind, name in _HEADERS.items():
        if head.startswith(f"**{name}"):
            return kind
    return None


def _client() -> httpx.Client:
    return httpx.Client(timeout=5.0, follow_redirects=False, trust_env=False)


def _error(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, dict):
        detail = detail.get("message")
    return detail if isinstance(detail, str) and detail else f"მაღაზიამ უარი თქვა ({response.status_code})."


def _terms(text: str) -> set[str]:
    text = text.casefold().strip()
    if text in {"", "მენიუ", "ჩქარა", "delivery", "საჭმელი", "კატალოგი", "menu", "food"}:
        return set()
    found = {term for term in _FOOD if term in text}
    if "ყავ" in text:
        found.add("ყავ")
    if found:
        return found
    return {tok.rstrip("ი")[:6] for tok in re.findall(r"[ა-ჰa-z]{3,}", text)
            if tok not in _STOP and not tok.startswith(("ეძებ", "დელივერ", "დილივერ"))}


def chqara_offers(text: str, limit: int = 6, *, district: str | None = None) -> list[dict]:
    """საჭმლისა და ყავის შეთავაზებები ჩქარას მენიუდან (ღია ადგილები, ხელმისაწვდომი პროდუქტები)."""
    url = base("chqara")
    if not url:
        raise ServiceShopError("„ჩქარას“ კატალოგი არ არის დაკავშირებული.")
    terms = _terms(text)
    out: list[dict] = []
    failures = 0
    with _client() as c:
        response = c.get(url + "/api/venues", params={"district": district} if district else None)
        if response.status_code == 422 and district:
            raise ServiceShopError("„ჩქარამ“ ეს უბანი ვერ ამოიცნო. რომელი თბილისის უბანი ვიგულისხმოთ?")
        response.raise_for_status()
        venues = [v for v in response.json()["venues"]
                  if isinstance(v, dict) and type(v.get("id")) is int and v["id"] > 0
                  and v.get("kind") in FOOD_KINDS and v.get("is_open") is True
                  and isinstance(v.get("name"), str)]
        for v in venues[:16]:
            try:
                detail = c.get(f"{url}/api/venues/{v['id']}")
                detail.raise_for_status()
                menu = detail.json()["menu"]
                if not isinstance(menu, list):
                    raise ValueError("invalid menu")
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                failures += 1
                continue
            for item in menu:
                if (not isinstance(item, dict) or item.get("is_available") is not True
                        or type(item.get("id")) is not int or item["id"] <= 0
                        or not isinstance(item.get("name"), str)
                        or type(item.get("price_minor")) is not int
                        or not 0 <= item["price_minor"] <= 10_000_000):
                    continue
                haystack = f"{item['name']} {item.get('section', '')} {v['name']}".casefold()
                if terms and not any(t in haystack for t in terms):
                    continue
                out.append({"venue_id": v["id"], "venue": v["name"], "emoji": v.get("emoji", ""),
                            "item_id": item["id"], "name": item["name"], "price_minor": item["price_minor"],
                            "min_order_minor": v.get("min_order_minor", 0),
                            "delivery_percent": v.get("delivery_percent"),
                            "eta_minutes": v.get("eta_minutes") if district else None})
                if len(out) >= limit:
                    return out
    if not out and failures:
        raise ServiceShopError("„ჩქარას“ მენიუ სრულად ვერ გადამოწმდა. სცადე ხელახლა.")
    return out


def chqara_districts() -> list[str]:
    with _client() as c:
        return list(c.get(base("chqara") + "/api/districts").json()["districts"])


def chqara_quote(venue_id: int, item_id: int, quantity: int, district: str) -> dict:
    with _client() as c:
        r = c.post(base("chqara") + "/api/food/quote", json={
            "venue_id": venue_id, "items": [{"item_id": item_id, "quantity": quantity}], "district": district})
    if r.status_code != 200:
        raise ServiceShopError(_error(r))
    return r.json()


def chqara_account(token: str | None) -> dict | None:
    """ბრაუზერში შესული ჩქარას მომხმარებელი, ან None."""
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{20,256}", token):
        return None
    try:
        with _client() as c:
            r = c.get(base("chqara") + "/api/auth/me", cookies={CHQARA_COOKIE: token})
        user = r.json().get("user") if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
    return user if isinstance(user, dict) else None


def chqara_order(token: str, order: dict) -> dict:
    """შეკვეთა მომხმარებლის ჩქარას ანგარიშით. order: venue_id, items, district, contact, address,
    payment_method (cash|card), card (მხოლოდ card-ზე), note."""
    try:
        with _client() as c:
            r = c.post(base("chqara") + "/api/food/orders", json=order, cookies={CHQARA_COOKIE: token})
    except httpx.HTTPError:
        raise ServiceShopError("„ჩქარა“ არ პასუხობს. შეკვეთა არ შექმნილა.") from None
    if r.status_code == 401:
        raise ServiceShopError("ჯერ შედით „ჩქარაში“, შემდეგ სცადეთ თავიდან.")
    if r.status_code != 201:
        raise ServiceShopError(_error(r))
    return r.json()["order"]


def crypto_offers(text: str, limit: int = 6) -> tuple[list[dict], dict]:
    url = base("crypto")
    if not url:
        raise ServiceShopError("Crypto Shop-ის კატალოგი არ არის დაკავშირებული.")
    query = text.casefold().strip()
    wanted = symbols(query)
    broad = query in {"", "ყველა", "ყველა მონეტა", "მონეტები", "კრიპტო", "crypto", "crypto shop", "all"}
    if not wanted and not broad:
        return [], {}
    with _client() as c:
        response = c.get(url + "/api/prices")
        response.raise_for_status()
        data = response.json()
    coins = [x for x in data["coins"] if isinstance(x, dict) and isinstance(x.get("symbol"), str)
             and (not wanted or x["symbol"] in wanted) and isinstance(x.get("name"), str)
             and type(x.get("gel")) in (float, int) and math.isfinite(x["gel"]) and 0 < x["gel"] < 1e9][:limit]
    return coins, {k: data.get(k) for k in ("fee_percent", "min_gel", "max_gel", "live")}


def crypto_buy(symbol: str, gel: float, card_number: str, address: str | None, session: str | None) -> dict:
    body = {"symbol": symbol, "gel": gel, "card_number": card_number}
    if address:
        body["address"] = address
    cookies = {CRYPTO_COOKIE: session} if session and len(session) > 20 else None
    try:
        with _client() as c:
            r = c.post(base("crypto") + "/api/buy", json=body, cookies=cookies)
    except httpx.HTTPError:
        raise ServiceShopError("Crypto Shop არ პასუხობს. ყიდვა არ შესრულებულა.") from None
    if r.status_code != 200:
        raise ServiceShopError(_error(r))
    return r.json()


def chqara_item(venue_id: int, item_id: int) -> dict:
    """მაღაზიიდან ხელახლა წაკითხული პროდუქტი (ფასი და სახელი არასოდეს მოდის მოდელისგან)."""
    with _client() as c:
        r = c.get(f"{base('chqara')}/api/venues/{int(venue_id)}")
    if r.status_code != 200:
        raise ServiceShopError("ეს ადგილი „ჩქარაში“ ვერ მოიძებნა.")
    data = r.json()
    v = data["venue"]
    if v.get("kind") not in FOOD_KINDS:
        raise ServiceShopError("აქედან მხოლოდ საჭმლისა და ყავის შეკვეთაა შესაძლებელი.")
    if not v.get("is_open"):
        raise ServiceShopError(f"„{v['name']}“ ახლა დაკეტილია.")
    item = next((m for m in data.get("menu", []) if m.get("id") == int(item_id)), None)
    if not item or not item.get("is_available"):
        raise ServiceShopError("ეს პროდუქტი ახლა მიუწვდომელია.")
    return {"venue_id": v["id"], "venue": v["name"], "emoji": v.get("emoji", ""), "item_id": item["id"],
            "name": item["name"], "price_minor": item["price_minor"], "min_order_minor": v.get("min_order_minor", 0)}


def crypto_coin(symbol: str) -> tuple[dict, dict]:
    coins, limits = crypto_offers("", limit=100)
    coin = next((c for c in coins if c.get("symbol") == symbol.upper()), None)
    if coin is None:
        raise ServiceShopError("ასეთი მონეტა Crypto Shop-ში არ არის.")
    return coin, limits
