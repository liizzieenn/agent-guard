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
         "query_ka": {"type": "string", "description": "რას ეძებს, მაგ. „კაპუჩინო კრუასანი“ ან „პიცა“"},
         "district_ka": {"type": "string", "maxLength": 50,
                         "description": "მხოლოდ თუ მომხმარებელმა დაასახელა თბილისის უბანი; არ გადასცე მისამართი."}},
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

PROMPT_KA = """მაღაზიის არჩევა: „ყველაფერი“ არის ნივთებისთვის; „ჩქარა“ საჭმლის, ყავისა და მიტანისთვის;
Crypto Shop მონეტის ფასისთვის. თუ „სოლანა“ ნიშნავს თერმოსის გადახდის მეთოდს, არ გადაიყვანო Crypto Shop-ში;
თუ გაურკვეველია მონეტის ფასს გულისხმობს თუ ნივთის გადახდას, ერთი მოკლე კითხვა დასვი. არ გაიმეორო უკვე მიღებული პასუხები.
„ჩქარასთვის“ გამოიყენე chqara_menu. მენიუ ფასით აჩვენე უბნის გარეშეც. თუ მომხმარებელს მიტანის დრო აინტერესებს
და უბანი არ უთქვამს, ჰკითხე მხოლოდ თბილისის უბანი. გამოიყენე დაბრუნებული ETA მხოლოდ შეფასებად; არ გამოიგონო დრო.
Crypto Shop-ში გამოიყენე crypto_prices. უცნობ აქტივზე ჰკითხე მონეტის სახელი ან სიმბოლო და სხვა მონეტებით ნუ ჩაანაცვლებ.
თუ live=false, ფასი საცდელია. კატალოგის ფასი არ არის გადახდის შეთავაზება.
ჩქარა: ნაღდი კურიერთან ან სატესტო ბარათი ფორმაში; Solana არ არის. Crypto Shop: ჩატის ბარათში სატესტო ბარათი;
Devnet-ით გადახდა ცალკე Crypto Shop-ის საიტზეა, არა ჩატში. არასდროს სთხოვო ჩატში ბარათის მონაცემი, ტელეფონი ან მისამართი.
ჯერ აჩვენე ვარიანტები და გადახდის გზები. request_service_order გამოიძახე მხოლოდ შემდეგ შეტყობინებაში ნათელი არჩევანის
ან დასტურის შემდეგ; ერთ ბარათზე ერთი ნივთი ან მონეტაა. შეკვეთა მხოლოდ მომხმარებლის მიერ ბარათის დადასტურებისას იქმნება."""


def _gel(minor: int) -> float:
    return round(minor / 100, 2)


async def run(s, name: str, a: dict) -> dict:
    try:
        if name == "chqara_menu":
            query = str(a.get("query_ka") or "")[:160]
            district = str(a.get("district_ka") or "").strip()[:50] or None
            args = {"district": district} if district else {}
            offers = await asyncio.to_thread(service_shops.chqara_offers, query, 8, **args)
            return {"offers": [{"venue_id": o["venue_id"], "item_id": o["item_id"], "name": o["name"],
                                "venue": o["venue"], "price_gel": _gel(o["price_minor"]),
                                "min_order_gel": _gel(o["min_order_minor"]),
                                "delivery_percent": o.get("delivery_percent"),
                                "estimated_minutes": o.get("eta_minutes")} for o in offers],
                    "district": district,
                    "delivery_percent": next((o["delivery_percent"] for o in offers
                                              if type(o.get("delivery_percent")) is int), None),
                    "payment_methods": ["ნაღდით კურიერთან", "სატესტო ბარათით წინასწარ (ფორმაში)"],
                    "no_match": not offers}
        if name == "crypto_prices":
            coins, limits = await asyncio.to_thread(service_shops.crypto_offers, str(a.get("query_ka") or "")[:100])
            return {"coins": [{"symbol": c["symbol"], "name": c["name"], "price_gel": c["gel"]} for c in coins],
                    **limits, "payment_methods": ["სატესტო ბარათით (ფორმაში)"],
                    "price_is_quote": False, "devnet_checkout": "მხოლოდ Crypto Shop-ის ცალკე საიტზე",
                    "no_match": not coins}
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
