"""Lookups for the local Delivery (ჩქარა) and Crypto Shop sites. The agent only searches; ordering happens
from the offer cards under the reply, after the user confirms (ui/components/service_shop.py)."""
import asyncio
import math
import os
import re
from urllib.parse import urlsplit

import httpx

_SITES = {
    "delivery": ("ჩქარა · Delivery", "DELIVERY_CATALOG_URL", "http://127.0.0.1:8012"),
    "crypto": ("Crypto Shop", "CRYPTO_CATALOG_URL", "http://127.0.0.1:8011"),
}
_DELIVERY = re.compile(r"\b(?:delivery|დილივერ\w*|დელივერ\w*|ჩქარა|კაპუჩინ\w*|კრუასან\w*|ყავ\w*|ხინკალ\w*|ხაჭაპურ\w*|ბურგერ\w*|პიც\w*|ლატე\w*|ესპრეს\w*|ამერიკან\w*|შაურმ\w*|საჭმელ\w*|საკვებ\w*|ტაქს\w*|რესტორან\w*|კაფე\w*)\b")
_RETAIL = re.compile(r"აპარატ|თერმოს|ჭიქ|ფინჯ|ყავის საფქვავ|ყავის მარცვლ")
_SCHEDULE = re.compile(r"ყოველ\w*|განრიგ|გამოწერ|ავტომატურ")
_CRYPTO = re.compile(r"crypto\s+shop|კრიპტო\w*")
_RATE = re.compile(r"ფას\w*|კურს\w*|ღირ\w*|მაჩვენ\w*|მოძებნ\w*|მიპოვნ\w*|შემიდარ\w*|იპოვ\w*|ნახ\w*")
_ALIASES = {
    "BTC": ("btc", "bitcoin", "ბიტკოინ"), "ETH": ("eth", "ethereum", "ეთერ"),
    "SOL": ("sol", "solana", "სოლანა"), "USDT": ("usdt", "tether", "ტეზერ", "ტეთერ"),
    "BNB": ("bnb", "ბინანს"), "XRP": ("xrp", "რიპლ"), "DOGE": ("doge", "dogecoin", "დოჯ"),
    "TON": ("ton", "toncoin", "ტონკოინ"), "ADA": ("ada", "cardano", "კარდანო"),
    "LTC": ("ltc", "litecoin", "ლაიტკოინ"),
}
_FOOD = ("კაპუჩინ", "კრუასან", "ლატე", "ამერიკან", "ესპრეს", "ხინკალ", "ხაჭაპურ",
         "ბურგერ", "პიც", "შაურმ", "სალათ", "სუშ", "დესერტ", "ჩიზქეიქ", "ყვავილ", "ჩაი", "ნამცხვ")
_STOP = set("მაჩვენე მოძებნე მომიძებნე იპოვე მინდა სად რომ არის და ერთი ორი რა ღირს კატალოგი მხოლოდ მიყიდე შემიკვეთე გთხოვ აპში მენიუ იხილე ჩქარა დელივერი დილივერი delivery ფასები ფასი რამე რა ონლაინ შემომთავაზე".split())


def sources() -> dict[str, tuple[str, str]]:
    out = {}
    for key, (name, variable, default) in _SITES.items():
        raw = os.getenv(variable, default).rstrip("/")
        try:
            url = urlsplit(raw)
            if (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
                    and url.port and url.username is None and not (url.path or url.query or url.fragment)):
                out[key] = (name, raw)
        except ValueError:
            pass
    return out


def symbols(text: str) -> set[str]:
    return {symbol for symbol, aliases in _ALIASES.items() if any(
        re.search(r"(?<!\w)" + re.escape(alias) + (r"\w*" if alias[0] >= "ა" else r"(?!\w)"), text)
        for alias in aliases
    )}


def catalog_for(text: str) -> str | None:
    normalized = text.casefold()
    has_crypto = bool(_CRYPTO.search(normalized))
    if re.search(r"გადაიხად|გადახდ|\bdevnet\b|ტრანზაქცი|საფულ", normalized) and not has_crypto:
        return None  # retail Solana checkout and wallet actions are not catalog queries
    if _SCHEDULE.search(normalized):
        return None  # don't consume existing subscription/scheduling conversation
    has_delivery = bool(_DELIVERY.search(normalized)) and not _RETAIL.search(normalized)
    has_crypto = has_crypto or bool(symbols(normalized) and _RATE.search(normalized) and not has_delivery)
    if has_crypto and has_delivery:
        return "both"
    if has_crypto:
        return "crypto"
    if has_delivery:
        return "delivery"
    return None


def _label(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()<>!#|~])", r"\\\1", " ".join(value.split())[:100])


async def _get(client: httpx.AsyncClient, base: str, path: str) -> dict:
    response = await client.get(base + path)
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict):
        raise ValueError("catalog response is not an object")
    return body


async def _delivery(client: httpx.AsyncClient, base: str, text: str) -> str:
    if "ტაქს" in text:
        return "ტაქსის გამოძახება „ჩქარას“ საიტზეა. აქედან საჭმლისა და ყავის შეკვეთა შეგიძლიათ."
    venues = (await _get(client, base, "/api/venues"))["venues"]
    if not isinstance(venues, list):
        raise ValueError("invalid venues")
    terms = {term for term in _FOOD if term in text}
    if not terms:
        if "ყავ" in text:
            terms.add("ყავ")
        elif not re.search(r"მენიუ|საჭმელ|საკვებ|რესტორან|კაფე", text):
            terms = {tok.rstrip("ი") for tok in re.findall(r"[ა-ჰa-z]{3,}", text)
                     if tok not in _STOP and not tok.startswith(("ეძებ", "დელივერ", "დილივერ"))}
    valid = [venue for venue in venues if isinstance(venue, dict) and type(venue.get("id")) is int
             and venue["id"] > 0 and isinstance(venue.get("name"), str)][:16]
    if not terms:
        return "\n".join(f"- {_label(v['name'])}" for v in valid[:5]) or "ობიექტები ვერ მოიძებნა."
    venue_responses = await asyncio.gather(
        *(_get(client, base, f"/api/venues/{v['id']}") for v in valid), return_exceptions=True)
    suggestions: dict[str, list[str]] = {term: [] for term in sorted(terms)}
    failures = 0
    for venue, detail in zip(valid, venue_responses):
        if isinstance(detail, BaseException):
            failures += 1
            continue
        menu = detail.get("menu")
        if not isinstance(menu, list):
            failures += 1
            continue
        for row in menu:
            if not isinstance(row, dict) or row.get("is_available") is not True:
                continue
            name, minor = row.get("name"), row.get("price_minor")
            if not isinstance(name, str) or type(minor) is not int or not 0 <= minor <= 10_000_000:
                continue
            haystack = " ".join(str(row.get(k, "")) for k in ("name", "section")).casefold()
            location = _label(venue["name"])
            if venue.get("is_open") is False:
                location += " (ამჟამად დაკეტილია)"
            line = f"- **{_label(name)}** · {location} · {minor / 100:.2f} ₾"
            for term in sorted(terms):
                if term in haystack or term in venue["name"].casefold():
                    suggestions[term].append(line)
    selected = list(dict.fromkeys(line for matches in suggestions.values() for line in matches[:3]))[:6]
    if not selected:
        return "შესაბამისი საკვები მენიუში ვერ ვიპოვე." + (" ზოგი მენიუ მიუწვდომელია." if failures else "")
    missing = [term for term, matches in suggestions.items() if not matches]
    output = "\n".join(selected) + "\n\nფასებს მიტანა (15%) ემატება. შესაკვეთად დააჭირეთ „შეკვეთას“ ქვემოთ."
    if missing:
        output += " ყველა მოთხოვნილი ვარიანტი ვერ მოიძებნა."
    if failures:
        output += " ზოგი მენიუ ვერ გადამოწმდა."
    return output


async def _crypto(client: httpx.AsyncClient, base: str, text: str) -> str:
    data = await _get(client, base, "/api/prices")
    requested = symbols(text)
    if not isinstance(data["coins"], list):
        raise ValueError("invalid coins")
    lines = []
    for coin in data["coins"]:
        if not isinstance(coin, dict):
            continue
        symbol, name, gel = coin.get("symbol"), coin.get("name"), coin.get("gel")
        if not isinstance(symbol, str) or symbol not in _ALIASES or (requested and symbol not in requested):
            continue
        if not isinstance(name, str) or type(gel) not in (int, float) or not math.isfinite(gel) or not 0 < gel < 1e9:
            continue
        price = f"{gel:,.6f}".rstrip("0").rstrip(".")
        lines.append(f"- **{symbol}** · {_label(name)} · {price} ₾")
    if not lines:
        return "შესაბამისი აქტივი ან ფასი კატალოგში ვერ ვიპოვე."
    basis = "კატალოგში მითითებული ფასები" if data.get("live") is True else "საცდელი ფასები, არა მიმდინარე საბაზრო კურსი"
    return "\n".join(lines[:8]) + f"\n\n{basis}. საყიდლად დააჭირეთ „ყიდვას“ ქვემოთ."


async def lookup(kind: str, text: str) -> str:
    where = sources()
    name, base = where.get(kind, (_SITES[kind][0], ""))
    if not base:
        return f"**{name}**\n\nკატალოგის მისამართი მიუწვდომელია."
    try:
        # No cookies, credentials, redirects, order, wallet or portfolio requests.
        async with httpx.AsyncClient(timeout=3.0, follow_redirects=False, trust_env=False) as client:
            body = await (_delivery if kind == "delivery" else _crypto)(client, base, text.casefold())
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError):
        body = "კატალოგს ახლა ვერ დავუკავშირდი. შეკვეთა ან გადახდა არ დაწყებულა."
    return f"**{name}**\n\n{body}"
