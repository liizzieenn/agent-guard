"""აგენტის ხელსაწყოები „ჩქარასთვის“ (საჭმელი, ყავა) და Crypto Shop-ისთვის.

აგენტი ეძებს და შეკვეთას ამზადებს (request_service_order), მაგრამ თავად ვერაფერს ყიდულობს: შეკვეთა იქმნება
მხოლოდ მაშინ, როცა მომხმარებელი UI-ის ბარათზე „ვადასტურებ“-ს დააჭერს (ui/components/service_shop.py).
ფასი და სახელი ყოველთვის მაღაზიიდან ხელახლა იკითხება, მოდელის მონაცემი არ გამოიყენება.
"""
import asyncio

import httpx

from . import service_shops
from .service_shops import ServiceShopError

PENDING_KIND = "service_order"
PENDING_TEXT = "შეკვეთის დეტალები ქვემოთაა. შეამოწმეთ და დაადასტურეთ; თქვენი დასტურის გარეშე არაფერი შეიკვეთება."

TOOLS = [
    {"name": "chqara_menu",
     "description": "„ჩქარა“: საჭმლისა და ყავის ძებნა ღია რესტორნებში, კაფეებსა და საცხობებში (მიტანით). "
                    "აბრუნებს venue_id, item_id, სახელს და ფასს. ტაქსი აქედან არ იძახება.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "query_ka": {"type": "string", "description": "რას ეძებს, მაგ. „კაპუჩინო კრუასანი“ ან „პიცა“"}},
         "required": ["query_ka"]}},
    {"name": "crypto_prices",
     "description": "Crypto Shop: მონეტების ფასები ლარში, საკომისიო და ყიდვის ლიმიტები.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "query_ka": {"type": "string", "description": "მონეტა, მაგ. „SOL“ ან „ბიტკოინი“; ცარიელი = ყველა"}}}},
    {"name": "request_service_order",
     "description": "როცა მომხმარებელმა „ჩქარაში“ კონკრეტული პროდუქტის შეკვეთა ან Crypto Shop-ში ყიდვა მოისურვა: "
                    "აჩვენე შეკვეთის ბარათი დასადასტურებლად. ერთ ბარათზე ერთი პროდუქტი/მონეტა. მისამართს, "
                    "ტელეფონს და ბარათს ჩატში ნუ ჰკითხავ: ისინი ბარათზე შეივსება. თავად არაფერი იყიდება.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "shop": {"type": "string", "enum": ["chqara", "crypto"]},
         "venue_id": {"type": "integer"}, "item_id": {"type": "integer"},
         "quantity": {"type": "integer", "minimum": 1, "maximum": 20},
         "symbol": {"type": "string"}, "gel": {"type": "number", "description": "რამდენ ლარად ყიდულობს"}},
         "required": ["shop"]}},
]
NAMES = {tool["name"] for tool in TOOLS}

PROMPT_KA = """„ჩქარა“ და Crypto Shop: საჭმელსა და ყავაზე (მიტანით) გამოიყენე chqara_menu, კრიპტოზე crypto_prices.
მოძებნილი ვარიანტები აჩვენე ფასით; „ჩქარაში“ მიტანა ღირებულების 15%-ია, Crypto Shop-ს თავისი საკომისიო აქვს.
გადახდა: „ჩქარა“ ნაღდით კურიერთან ან ბარათით წინასწარ, Crypto Shop მხოლოდ ბარათით (ბარათი ფორმაში შეიყვანება, არა ჩატში).
ჯერ აჩვენე ვარიანტები და გადახდის გზები და ჰკითხე, რომელს შეუკვეთავს; request_service_order გამოიძახე მხოლოდ
მას შემდეგ, რაც მომხმარებელი მომდევნო შეტყობინებაში აირჩევს ან დაადასტურებს; ერთი შეკვეთის ბარათი ერთ პროდუქტზე. თუ ორი სხვადასხვა
პროდუქტი უნდა, ჯერ პირველი გააფორმე და შემდეგ შესთავაზე მეორე. შეკვეთა მხოლოდ ბარათის დასტურით იქმნება."""


def _gel(minor: int) -> float:
    return round(minor / 100, 2)


async def run(s, name: str, a: dict) -> dict:
    try:
        if name == "chqara_menu":
            offers = await asyncio.to_thread(service_shops.chqara_offers, str(a.get("query_ka") or ""), 8)
            return {"offers": [{"venue_id": o["venue_id"], "item_id": o["item_id"], "name": o["name"],
                                "venue": o["venue"], "price_gel": _gel(o["price_minor"]),
                                "min_order_gel": _gel(o["min_order_minor"])} for o in offers],
                    "delivery_percent": 15, "payment_methods": ["ნაღდით კურიერთან", "ბარათით წინასწარ (ფორმაში)"]}
        if name == "crypto_prices":
            coins, limits = await asyncio.to_thread(service_shops.crypto_offers, str(a.get("query_ka") or ""))
            return {"coins": [{"symbol": c["symbol"], "name": c["name"], "price_gel": c["gel"]} for c in coins],
                    **limits, "payment_methods": ["ბარათით (ფორმაში)"]}
        if name == "request_service_order":
            return await _request(s, a)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {"error": "მაღაზია ახლა არ პასუხობს. სცადე ცოტა ხანში."}
    except ServiceShopError as exc:
        return {"error": str(exc)}
    raise KeyError(name)


def _user_turns(s) -> int:
    return sum(m.get("role") == "user" and isinstance(m.get("content"), str)
               and not m["content"].startswith("[UI]") for m in s.messages)


async def _request(s, a: dict) -> dict:
    if s.pending:
        return {"error": "ჯერ დაასრულე მიმდინარე დასტური."}
    if _user_turns(s) < 2:
        return {"error": "ჯერ აჩვენე ვარიანტები ფასით და დაელოდე მომხმარებლის არჩევანს; შეკვეთის ბარათი ჯერ ადრეა."}
    if a.get("shop") == "chqara":
        if a.get("venue_id") is None or a.get("item_id") is None:
            return {"error": "მიუთითე chqara_menu-დან მიღებული venue_id და item_id."}
        offer = await asyncio.to_thread(service_shops.chqara_item, a["venue_id"], a["item_id"])
        s.pending = {"kind": PENDING_KIND, "shop": "chqara", "offer": offer,
                     "quantity": max(1, min(20, int(a.get("quantity") or 1)))}
        return {"status": "pending_user", "item": offer["name"], "venue": offer["venue"]}
    if a.get("shop") == "crypto":
        coin, limits = await asyncio.to_thread(service_shops.crypto_coin, str(a.get("symbol") or ""))
        gel = float(a.get("gel") or 0) or None
        s.pending = {"kind": PENDING_KIND, "shop": "crypto", "coin": coin, "limits": limits, "gel": gel}
        return {"status": "pending_user", "symbol": coin["symbol"]}
    return {"error": "shop უნდა იყოს chqara ან crypto."}


def finish(s, summary: str | None) -> str:
    """UI: მომხმარებელმა შეკვეთა დაადასტურა (summary) ან გააუქმა (None)."""
    if not s.pending or s.pending.get("kind") != PENDING_KIND:
        return "შეკვეთის მოთხოვნა აღარ არის აქტიური."
    s.pending = None
    reply = summary or "კარგი, შეკვეთას არ ვაფორმებ. თუ გსურთ, სხვა ვარიანტს მოვძებნი."
    note = "[UI] მომხმარებელმა შეკვეთა დაადასტურა და შესრულდა." if summary else "[UI] მომხმარებელმა შეკვეთა გააუქმა."
    s.messages.extend([{"role": "user", "content": note}, {"role": "assistant", "content": reply}])
    return reply
