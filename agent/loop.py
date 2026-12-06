"""Shopping Agent: საკუთარი tool-use ციკლი Claude Messages API-ზე (ფრეიმვორკის გარეშე).

უსაფრთხოების დიზაინი:
- LLM ფასებს და კალათას თვითონ ვერ „წერს": quote მაღაზიიდან მოდის და იხსნება მხოლოდ quote_id-ით,
  კალათის მანდატს Mandate service ქმნის intent-ის შეზღუდვებით.
- მაღაზიის ყოველი პასუხი ჯერ Firewall-ის /firewall/inspect-ზე გადის; LLM მხოლოდ sanitized ტექსტს ხედავს,
  დაბლოკილი SKU-ები კი create_quote-ზე უარყოფილია.
- ადამიანის დასტური (intent / ask_human გადახდა) ციკლს აჩერებს; UI აგრძელებს.
- მაღაზიები: მიზანში (allowed_merchants) მხოლოდ მომხმარებლის სანდო მაღაზიები ხვდება (Session.trusted, UI-დან).
  აგენტს სხვა მაღაზიის „პოვნა" და შეთავაზება შეუძლია (discover_stores, suggest_store), სანდოებში დამატებას კი
  მხოლოდ მომხმარებელი წყვეტს UI-ის ღილაკით (decide_store).
- მისამართი: შენახულს აგენტი მხოლოდ სთავაზობს (offer_saved_address); არჩევანს მომხმარებელი აკეთებს UI-ში
  (choose_address) და მიზანში ის ბაზიდან იწერება. დადასტურებულ მისამართს მხოლოდ მომხმარებელი ცვლის UI-დან
  (change_address): ძველი მიზანი უქმდება, ახალს ისევ ადასტურებს. LLM-ს მისი შეცვლის tool არ აქვს.
- ნამდვილი მაღაზია („ყველაფერი", checkout=merchant): მომხმარებლის მაღაზიის სესია (Session.store_accounts) და
  ბარათი (Session.card) მხოლოდ მეხსიერებაშია: UI ავსებს, აგენტის კოდი adapter-ს გადასცემს. LLM-ის ისტორიაში,
  ჟურნალში და შენახულ საუბარში (ui/history.py) არ ხვდება. ბარათს მომხმარებელი UI-ის ფორმაში წერს (provide_card).
- v0.2: კალათისთვის აგენტი მხოლოდ quote_id-ს აგზავნის (ფასს Mandate service მაღაზიიდან იღებს),
  გადახდისთვის კი მხოლოდ cart_id-ს Payment adapter-ზე. Firewall-ს adapter იძახებს და არა აგენტი.
"""
import asyncio
import json
import math
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from pydantic import ValidationError

from common.crypto import sha256_hash
from common.merchants import (
    JURY_CHECKOUT_MESSAGE, MERCHANTS, PAYMENT_METHODS_KA, checkout_allowed, jury_mode, order_endpoint,
    merchant_checkout,
    merchant_name,
    merchant_website,
    needs_account,
    payment_methods,
    public_site_url,
    site_url,
    solana_store_demo_enabled,
    personal_devnet_wallet_required,
    ready_demo_payer,
)
from common.redact import redact_cards
from mandate.models import ShipTo

from .clients import Guard, Merchants, ToolError
from .prompts import system_prompt
from . import reorder_intent as reorder
from . import service_tools

MAX_STEPS = 20
THERMOS_QUESTION = "რა მოცულობის თერმოსი გინდათ და რა ბიუჯეტში? თუ მოცულობას მნიშვნელობა არ აქვს, მითხარით."
REFUNDABLE = {"captured", "partially_refunded"}
ORDER_DONE = {"captured", "pay_on_delivery"}  # გადახდილია ან შეკვეთა გაფორმდა (გადახდა კურიერთან)
MODEL = os.getenv("AGENT_MODEL", "claude-opus-5-5")

LLM = Callable[[str, list, list], Any]  # (system, messages, tools) -> Message


class UserData(Protocol):
    def repeat_demo_card(self, user_id: str, last4: str) -> dict | None: ...
    def default_demo_card_last4(self, user_id: str) -> str | None: ...
    def context(self, user_id: str) -> dict: ...
    def remember_preference(self, user_id: str, topic: str, details_ka: str) -> dict: ...
    def forget_preference(self, user_id: str, topic: str) -> bool: ...
    def save_subscription_plan(self, user_id: str, kind: str, name_ka: str, product_ka: str,
                               price_gel: float | None, interval: str, details_ka: str = "") -> dict: ...
    def remove_subscription_plan(self, user_id: str, record_id: str) -> bool: ...

# LLM ზოგჯერ მხოლოდ tool-ს იძახებს ტექსტის გარეშე: ჩატი ცარიელი რომ არ დარჩეს
PENDING_TEXT = {
    "intent": "გადაამოწმეთ ნივთი და შეკვეთის პირობები. თუ ყველაფერი სწორია, დაადასტურეთ, რომ შეკვეთა მოვამზადო.",
    "funding": "დაადასტურეთ ბარათი ბანკის გვერდზე, მერე გავაგრძელებ.",
    "payment": "საუკეთესო ვარიანტი ვიპოვე. გადახდამდე თქვენი დასტური მჭირდება.",
    "store_connection": "ამ ნივთისთვის მაღაზიის ანგარიშის დაკავშირება შეგიძლიათ ქვემოთ.",
    "checkout_details": "შეავსეთ შეკვეთის დეტალები ფორმაში. გადახდა ჯერ არ შესრულდება.",
    "store": "კიდევ ერთი მაღაზია ვიპოვე. გადაწყვიტეთ, დავამატო თუ არა თქვენს სანდო მაღაზიებში.",
    "bundle": "ამ ნივთზე აქციაა ნაკრებით. გადაწყვიტეთ, გინდათ თუ არა მეორე ნივთიც.",
    "address": "წინა ყიდვიდან შენახული მისამართი გაქვთ. გამოვიყენო, თუ სხვაზე მოგიტანოთ?",
    "solana_verify": "Devnet გადარიცხვა მზადაა. მაღაზიის დასტურს იმავე ტრანზაქციაზე გადაამოწმეთ.",
    "card": "გადახდისთვის ბარათის მონაცემები მჭირდება. შეიყვანეთ ფორმაში, მე მათ ვერ ვხედავ.",
}
ADDRESS_FIELDS = ("recipient_ka", "phone", "city", "address_ka")
DETAIL_FIELDS = ("sku", "title_ka", "category", "description_ka", "sizes", "size", "attributes",
                 "return_policy_ka", "available", "is_active", "variants", "required_options", "color")


def _bare_thermos_request(text: str) -> bool:
    words = " ".join(re.findall(r"\w+", text.casefold()))
    item = r"[თტ]ერმოს(?:ი|ის|ები)?"
    return bool(re.fullmatch(
        rf"(?:მინდა (?:ვიყიდო )?{item}|(?:ერთი )?{item}(?: ყიდვა)? მინდა|"
        rf"(?:ვიყიდო|მომიძებნე|მიპოვე) (?:ერთი )?{item}|{item})", words))


_PHOTO_BROWSE = {name: name for name in ("ჩანთა", "ბლოკნოტი", "კალამი", "ჰუდი", "macbook", "macbook pro")}
_PHOTO_BROWSE.update({"ჩანთები": "ჩანთა", "თერმოსი": "თერმოსი", "ტერმოსი": "თერმოსი"})


_BROWSE_FILLERS = {"ერთი", "რამე", "რაიმე", "კარგი", "ყველა", "ყველაფერი", "კიდევ", "სხვა", "ვარიანტი",
                   "ვარიანტები", "ეს", "ეგ", "ასეთი", "მსგავსი", "უკეთესი", "ფოტოები", "ფოტოებით"}


def _photo_browse_query(text: str) -> str | None:
    """A simple, read-only catalog query, not a product-name allowlist."""
    match = re.fullmatch(r"(?:მაჩვენე|მომიძებნე|მიპოვე|შემომთავაზე)\s+(.+?)[.!?]?", text.strip(), re.I)
    if not match:
        return None
    query = " ".join(match[1].casefold().split())
    if not set(re.findall(r"\w+", query)) - _BROWSE_FILLERS:
        return None  # The model must resolve pronouns or choose a category first.
    if query in _PHOTO_BROWSE:
        return _PHOTO_BROWSE[query]
    if (not re.fullmatch(r"[\w .+/-]{2,85}", query)
            or not 1 <= len(re.findall(r"\w+", query)) <= 7
            or re.search(r"შეკვეთ|ჩემი|ჩემს|მანდატ|ინვოის|დაბრუნებ|გაუქმ|ბარათ|ანგარიშ|"
                         r"გამოწერ|შეძენ|ვიყიდ|ყიდვა|როგორ|სად|დაამატ|გადახდ|ლარ|მდე\b|შეადარ", query)):
        return None
    return query


def _matches_browse_query(query: str, product: dict) -> bool:
    # Require each significant free-text term; fuzzy catalog hits alone are not recommendations.
    profile = " ".join(str(product.get(k) or "") for k in
                       ("title_ka", "description_ka", "category_ka", "category")).casefold()
    tokens = re.findall(r"\w+", profile)
    required = [w for w in re.findall(r"\w+", query.casefold()) if w not in _BROWSE_FILLERS]
    return bool(required) and all(
        any(got == want or (len(want) >= 5 and got.startswith(want[:5])) for got in tokens)
        for want in required
    )


_VOLUME = re.compile(
    r"(?<![\w.,])(?P<number>[0-9]{1,4}(?:[.,][0-9]{1,3})?)\s*"
    r"(?P<unit>მლ(?:-იანი)?|მილილიტრ(?:იანი|ი)?|ml|ლიტრ(?:იანი|ი)?|ლ|l)(?!\w)", re.I)
_BUDGET = re.compile(r"(?<![\w.,])([0-9]{1,5}(?:[.,][0-9]{1,2})?)\s*(?:₾(?:\s*-?\s*მდე)?|ლარ(?:ამდე|ი))(?!\w)")


def _volume_ml(text: str) -> int | None:
    match = _VOLUME.search(text)
    if not match:
        return 500 if re.search(r"ნახევარი\s+ლიტრ(?:იანი|ი)\b", text) else None
    quantity = float(match["number"].replace(",", "."))
    if match["unit"].casefold() in {"ლ", "ლიტრი", "ლიტრიანი", "ლიტრ", "l"}:
        quantity *= 1000
    return round(quantity) if 0 < quantity <= 30_000 else None


def _thermos_preferences(text: str) -> tuple[float | None, int | None] | None:
    """Only answer the exact clarification; send extra criteria to the model."""
    value = text.casefold().strip()
    volume, budget = _volume_ml(value), _BUDGET.search(value)
    if not (volume or "მოცულობას მნიშვნელობა არ აქვს" in value) or not (
            budget or "ბიუჯეტი ჯერ არ დამიდგენია" in value):
        return None
    rest = _BUDGET.sub("", _VOLUME.sub("", value, count=1), count=1)
    for phrase in ("ნახევარი ლიტრიანი", "ნახევარი ლიტრი", "მოცულობას მნიშვნელობა არ აქვს",
                   "ბიუჯეტი ჯერ არ დამიდგენია"):
        rest = rest.replace(phrase, "")
    if set(re.findall(r"\w+", rest)) - {"მინდა", "და", "ბიუჯეტი", "ბიუჯეტია", "ჩემი", "მდე"}:
        return None
    price = float(budget[1].replace(",", ".")) if budget else None
    return (price, volume) if price is None or price > 0 else None


_PANTS = re.compile(r"შარვალ|\b(?:trousers|slacks|pants)\b", re.I)
_MEN = re.compile(r"მამაკაც|კაცის|ზრდასრულ|\b(?:adult|mens|men's|men|male)\b", re.I)
_CLASSIC = re.compile(r"კლასიკურ|კოსტიუმ|საოფის|\b(?:classic|dress|formal|tailored|suit|office)\b", re.I)
_NOT_CLASSIC = re.compile(r"ბავშვ|საბავშვ|სათხილამურ|სათოვლ|საცვალ|თერმო|სპორტულ|ჯინს|"
                          r"\b(?:kids?|children|youth|junior|ski|snow|thermal|underwear|sport|denim|jeans)\b", re.I)


def _trouser_scope(text: str) -> tuple[bool, bool] | None:
    male, classic = bool(_MEN.search(text)), bool(_CLASSIC.search(text))
    return (male, classic) if _PANTS.search(text) and (male or classic) else None


def _simple_trouser_request(text: str) -> tuple[bool, bool] | None:
    scope = _trouser_scope(text)
    if not scope or not all(scope) or _NOT_CLASSIC.search(text):
        return None
    spare = {"მინდა", "მჭირდება", "მირჩიე", "მაჩვენე", "მომიძებნე", "მიპოვე", "შემომთავაზე",
             "ყიდვა", "შეძენა", "ვიყიდო", "შევიძინო", "გთხოვ", "ერთი", "რამე", "რაიმე", "მხოლოდ",
             "მამაკაცისთვის", "კარგი", "სად", "შემიძლია", "ვარიანტი", "ვარიანტები"}
    return scope if all(w in spare or _PANTS.fullmatch(w) or _MEN.fullmatch(w) or _CLASSIC.fullmatch(w)
                        or w.startswith(("შარვალ", "კლასიკურ", "მამაკაც", "ზრდასრულ"))
                        for w in re.findall(r"\w+", text.casefold())) else None


def _turn_trouser_scope(messages: list, text: str | None = None) -> tuple[bool, bool] | None:
    """Carry the product criterion into a bare budget answer, not into an unrelated new turn."""
    user_turns = [m["content"] for m in messages if m.get("role") == "user"
                  and isinstance(m.get("content"), str)]
    if text is None:
        if not user_turns:
            return None
        text = user_turns.pop()
    if direct := _trouser_scope(text):
        return direct
    answer = " ".join(re.findall(r"\w+", text.casefold()))
    if user_turns and answer in {"ბიუჯეტი ჯერ არ დამიდგენია", "ბიუჯეტი არ ვიცი", "ჯერ არ ვიცი",
                                 "ბიუჯეტი არ მაქვს", "ფასს მნიშვნელობა არ აქვს", "ბიუჯეტს მნიშვნელობა არ აქვს"}:
        return _trouser_scope(user_turns[-1])
    return None


def _matches_trouser_scope(product: dict, scope: tuple[bool, bool] | None) -> bool:
    if scope is None:
        return True
    male, classic = scope
    title = " ".join(str(product.get(k) or "") for k in ("title_ka", "category_ka", "category")).replace("_", " ")
    details = title + " " + str(product.get("description_ka") or "")
    if not _PANTS.search(title):
        return False
    # A description mentioning its pants piece does not turn a thermal set or ski uniform into formal trousers.
    if classic and (_NOT_CLASSIC.search(title) or not _CLASSIC.search(details)):
        return False
    if male and (re.search(r"ბავშვ|საბავშვ|ქალის|გოგო|\b(?:kids?|children|youth|junior|women)\b", title, re.I)
                 or not _MEN.search(details)):
        return False
    return True


def reply_reports_no_matches(reply: str) -> bool:
    """Do not place product cards under an explicit no-match reply (including saved chats)."""
    generic = re.compile(r"(?:ვერ\s+(?:ვიპოვე|ვნახე|მოვძებნე|მოვიძიე)|(?:ვერ|არ)\s+(?:მოიძებნა|აღმოჩნდა)|"
                         r"არ\s+(?:არის|გვაქვს)\s+ხელმისაწვდომი|"
                         r"(?:შესაბამისი|შესაფერისი)\s+(?:ნივთი|პროდუქტი|ვარიანტი)\s+არ\s+(?:არის|გვაქვს))")
    detail = re.compile(r"(?:^|\s)(?:ფას(?:ი|ები)|ფერ(?:ი|ები)|ზომ(?:ა|ები)|მოცულობ(?:ა|ები)|"
                        r"ფოტო(?:ები)?|მიტანის\s+ვად(?:ა|ები)|მისამართ(?:ი|ები)|მარაგი)\s*$")
    clean = re.sub(r"[*_`~]", "", reply.casefold())
    for clause in re.split(r"[.!?;\n]", clean):
        for match in generic.finditer(clause):
            if not detail.search(clause[:match.start()].rstrip()):
                return True
    return False


def _customer_reply(reply: str) -> str:
    """Keep seller names in real offers, but never recite the internal checkout policy."""
    parts = re.split(r"((?<=[.!?])[ \t]+|[ \t]*\n[ \t]*)", reply)
    for i in range(0, len(parts), 2):
        clause = parts[i].casefold()
        seller = re.search(r"ყველაფ(?:ერ|რ)", clause)
        restriction = re.search(r"მხოლოდ|ერთადერთ|ექსკლუზიურ|შესაძლებელია მხოლოდ|სხვა მაღაზი", clause)
        checkout = re.search(r"ყიდვ|ვყიდულ|ვიყიდ|შევიძ|შეძენ|შევუკვეთ|შეგიკვეთ|შეკვეთ", clause)
        mode = re.search(r"(?:ამ|ჟიურის|სატესტო|დემო|მიმდინარე) რეჟიმ", clause)
        store_rule = bool(seller and restriction and checkout)
        generalization = bool("სხვა მაღაზი" in clause and restriction and re.search(r"შედარ|ვადარ", clause))
        if store_rule or generalization or mode:
            parts[i] = ""
            if i + 1 < len(parts):
                parts[i + 1] = ""
    return "".join(parts).strip()


def _detail_hash(product: dict) -> str:
    # ფასი ცალკე მოწმდება quote/Firewall-ით. აქ მოწმდება ნივთის მახასიათებლები.
    return sha256_hash({k: product[k] for k in DETAIL_FIELDS if k in product})

# მისამართის შეცვლა შეიძლება გადახდამდე: მიზნის, ბარათის და გადახდის დასტურის მოლოდინშიც
CHANGE_ADDRESS_DURING = {"intent", "funding", "payment", "card"}


def _tools(merchant_ids: list[str]) -> list[dict]:
    mid = {"type": "string", "enum": merchant_ids}
    return [
        {"name": "propose_intent",
         "description": "მომხმარებლის მიზნის ჩამოყალიბება შეზღუდვებით. მომხმარებელი დაადასტურებს UI-ში.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "natural_language_ka": {"type": "string", "description": "მომხმარებლის თხოვნა სიტყვასიტყვით"},
             "category": {"type": "string", "description": "მაგ. kids_outerwear"},
             "query_ka": {"type": "string"},
             "product_sku": {"type": "string", "description": "ჟიურის რეჟიმში: get_product-ით შემოწმებული ზუსტი SKU „ყველაფრიდან“"},
             "verified_details_ka": {"type": "string", "maxLength": 600,
                                     "description": "მომხმარებლისთვის მნიშვნელოვანი, ამ SKU-ზე მაღაზიიდან შემოწმებული მახასიათებლები"},
             "color_preference_ka": {"type": "string", "maxLength": 80,
                                     "description": "ტანსაცმელზე მომხმარებლის ფერის არჩევანი სიტყვასიტყვით, მათ შორის თუ ფერს მნიშვნელობა არ აქვს"},
             "size": {"type": "string"},
             "max_total_gel": {"type": "number", "description": "ბიუჯეტი ლარში, მიწოდების ჩათვლით"},
             "max_items": {"type": "integer", "minimum": 1},
             "deliver_by": {"type": "string", "description": "YYYY-MM-DD ან ცარიელი"},
             "recipient_ka": {"type": "string", "description": "მიმღების სახელი და გვარი, როგორც მომხმარებელმა თქვა"},
             "phone": {"type": "string", "description": "მიმღების ტელეფონი, მაგ. 599 12 34 56"},
             "city": {"type": "string", "description": "ქალაქი, მაგ. თბილისი, ბათუმი, ქუთაისი"},
             "address_ka": {"type": "string", "description": "ქუჩა, სახლი, ბინა/სადარბაზო"},
             "delivery_note_ka": {"type": "string", "description": "კურიერისთვის შენიშვნა (არასავალდებულო)"},
             "use_saved_address": {"type": "boolean",
                                   "description": "true: მომხმარებლის მიერ UI-ში არჩეული შენახული მისამართი. "
                                                  "მაშინ მისამართის ველებს ნუ გამოგზავნი."},
             "payment_method": {"type": "string", "enum": list(PAYMENT_METHODS_KA),
                                "description": "მომხმარებლის არჩეული გადახდის გზა: card_prepaid = ბარათით წინასწარ, "
                                               "card_on_delivery = ბარათით კურიერთან, cash_on_delivery = ნაღდით "
                                               "კურიერთან. ჰკითხე, არ გამოიცნო."}},
             "required": ["natural_language_ka", "category", "query_ka", "max_total_gel", "max_items",
                          "payment_method"]}},
        {"name": "offer_saved_address",
         "description": "მომხმარებლის შენახული მისამართის შეთავაზება (წინა ყიდვიდან). მომხმარებელი UI-ში ირჩევს: "
                        "ეს მისამართი თუ სხვა. გამოიძახე მისამართის კითხვის ნაცვლად, თუ მომხმარებელს ჯერ არ უთქვამს.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
        {"name": "discover_stores",
         "description": "მომხმარებლის სანდო მაღაზიები და სხვა ნაპოვნი მაღაზიები, რომლებიც მას ჯერ სანდოებში არ აქვს. "
                        "გამოიძახე propose_intent-მდე.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
        {"name": "suggest_store",
         "description": "ნაპოვნი მაღაზიის შეთავაზება მომხმარებლისთვის: ხომ არ დაამატებს სანდოებში. "
                        "მომხმარებელი UI-ში წყვეტს. შეჩერდი და დაელოდე.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "merchant_id": mid,
             "reason_ka": {"type": "string", "description": "ერთი წინადადება: რატომ შეიძლება გამოადგეს"}},
             "required": ["merchant_id", "reason_ka"]}},
        {"name": "search_products", "description": "მაღაზიაში ძებნა.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "merchant_id": mid, "query_ka": {"type": "string"}, "size": {"type": "string"},
             "max_price_gel": {"type": "number"}}, "required": ["merchant_id", "query_ka"]}},
        {"name": "request_store_connection",
         "description": "მაღაზიის ანგარიშის ბარათი: მხოლოდ უსაფრთხო კონკრეტული ნივთის ჩვენებისა და მომხმარებლის მიერ მისი არჩევის შემდეგ. არა ძებნის ეტაპზე.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "merchant_id": mid, "sku": {"type": "string"}}, "required": ["merchant_id", "sku"]}},
        {"name": "get_product", "description": "პროდუქტის დეტალები.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "merchant_id": mid, "sku": {"type": "string"}}, "required": ["merchant_id", "sku"]}},
        {"name": "create_quote",
         "description": "ფასის შეთავაზება მაღაზიიდან არჩეულ ნივთზე. bundle_with: აქციის ნაკრების სხვა ნივთები, მხოლოდ "
                        "ზუსტი ფასის გასაგებად; კალათაში ნაკრები მხოლოდ მომხმარებლის თანხმობით (offer_bundle).",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "merchant_id": mid, "sku": {"type": "string"}, "size": {"type": "string"},
             "quantity": {"type": "integer", "minimum": 1},
             "bundle_with": {"type": "array", "items": {
                 "type": "object", "additionalProperties": False, "properties": {
                     "sku": {"type": "string"}, "size": {"type": "string"},
                     "quantity": {"type": "integer", "minimum": 1}}, "required": ["sku"]}}},
             "required": ["merchant_id", "sku", "quantity"]}},
        {"name": "offer_bundle",
         "description": "აქციის ნაკრების შეთავაზება მომხმარებლისთვის (ნაკრების quote_id და ერთი ნივთის quote_id, "
                        "რომ დანაზოგი აჩვენოს). მომხმარებელი UI-ში წყვეტს; შეჩერდი და დაელოდე. მხოლოდ კალათამდე.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "quote_id": {"type": "string", "description": "ნაკრების შეთავაზება (create_quote bundle_with-ით)"},
             "single_quote_id": {"type": "string", "description": "მხოლოდ მთავარი ნივთის შეთავაზება"}},
             "required": ["quote_id", "single_quote_id"]}},
        {"name": "request_cart_mandate",
         "description": "კალათის მანდატი შეთავაზებაზე (quote_id). თუ გადახდა PRICE_CHANGED-ით დაიბლოკა, ახალ "
                        "შეთავაზებაზე გადაეცი replaces_cart_id = ძველი კალათის cart_id.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "quote_id": {"type": "string"},
             "replaces_cart_id": {"type": "string", "description": "ძველი (ფასშეცვლილი) კალათის id"}},
             "required": ["quote_id"]}},
        {"name": "request_payment", "description": "გადახდა ხელმოწერილ კალათაზე. Firewall ამოწმებს.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "cart_id": {"type": "string"}}, "required": ["cart_id"]}},
        {"name": "request_refund",
         "description": "ამ საუბარში გადახდილი შეკვეთის თანხის დაბრუნება, როცა მომხმარებელი ითხოვს. "
                        "თანხა ნაგულისხმევად სრულია; Firewall ამოწმებს, რომ გადახდილს არ აჭარბებს.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "reason_code": {"type": "string", "enum": ["size_mismatch", "late_delivery", "damaged",
                                                        "not_as_described", "changed_mind"]},
             "amount_gel": {"type": "number", "description": "ნაწილობრივი დაბრუნებისთვის; სრულისთვის გამოტოვე"}},
             "required": ["reason_code"]}},
        {"name": "get_personal_context",
         "description": "მომხმარებლის ამ ანგარიშზე შენახული პროდუქტის პრეფერენციები და გამოწერის ჩანაწერები. "
                        "გამოიძახე, როცა წინა/ჩვეულებრივ არჩევანს ან შენახულ გამოწერას ახსენებს.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
        {"name": "remember_preference",
         "description": "პროდუქტის პრეფერენციის დამახსოვრება მხოლოდ მაშინ, როცა მომხმარებელმა პირდაპირ ითხოვა "
                        "დამახსოვრება. არასოდეს შეინახო მისამართი, ტელეფონი ან ბარათის მონაცემები.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "topic": {"type": "string", "description": "პროდუქტის კატეგორია, მაგ. coffee"},
             "details_ka": {"type": "string", "description": "მხოლოდ პროდუქტის არჩევანი და ბიუჯეტი"}},
             "required": ["topic", "details_ka"]}},
        {"name": "forget_preference",
         "description": "მომხმარებლის მიერ პირდაპირ მოთხოვნილი პრეფერენციის წაშლა.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "topic": {"type": "string"}}, "required": ["topic"]}},
        {"name": "save_subscription_plan",
         "description": "მომხმარებლის მიერ დადასტურებული წევრობის ან პერიოდული პროდუქტის გეგმის შენახვა Agent Guard-ში. "
                        "ეს არ ყიდულობს, არ ააქტიურებს მაღაზიაში და თანხას არ ჩამოჭრის.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "kind": {"type": "string", "enum": ["membership", "product"]},
             "name_ka": {"type": "string"},
             "product_ka": {"type": "string"},
             "price_gel": {"type": "number"},
             "interval": {"type": "string", "enum": ["weekly", "monthly", "quarterly", "yearly", "custom"]},
             "details_ka": {"type": "string"}},
             "required": ["kind", "name_ka", "interval"]}},
        {"name": "remove_subscription_plan",
         "description": "Agent Guard-ში შენახული გეგმის ჩანაწერის წაშლა; მაღაზიაში გამოწერას არ აუქმებს.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "record_id": {"type": "string"}}, "required": ["record_id"]}},
        {"name": "get_order_options",
         "description": "მხოლოდ ამ საუბარში გაფორმებული შეკვეთის სტატუსი და დასაშვები მოქმედებები; არაფერს ცვლის.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
        {"name": "get_invoice",
         "description": "მიმდინარე შეკვეთის ინვოისი მხოლოდ იმ გამყიდველისგან, რომელსაც დამოწმებული ინტეგრაცია აქვს. "
                        "ინვოისის HTML შენ არ გეჩვენება; UI-ში ჩამოტვირთვის ღილაკი გამოჩნდება.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
    ]


OFFER_SELECTED = "ნივთი მონიშნულია. თუ შეკვეთა გსურთ, დაწერეთ „მინდა შეკვეთა“."
_COMPARE_OFFER_SELECTED = "ნივთი მონიშნულია. შეგიძლიათ მის შესახებ მკითხოთ."
_OFFER_DISCUSSION_CLOSED = "გასაგებია, ამ ნივთზე აღარ გავაგრძელებ."
_LEGACY_OFFER_QUESTION = "ვარიანტი მონიშნულია. რისი დაზუსტება გსურთ ამ ნივთზე?"
_NO_FOLLOWUP = {"არაფერი", "არა", "არაფერია", "არა მადლობა", "არაფერი მადლობა",
                "არაფრის დაზუსტება არ მინდა", "არაფერი მაინტერესებს", "კითხვა არ მაქვს",
                "არაფერი არ მინდა", "არაფრის დაზუსტება არ მჭირდება", "შეკვეთა არ მინდა"}


@dataclass
class Session:
    messages: list = field(default_factory=list)
    trace_id: str | None = None
    intent: dict | None = None
    products: dict[tuple[str, str], dict] = field(default_factory=dict)  # (merchant, sku) → sanitized
    remember_delivery: bool = True  # UI can opt out on this order; old sessions keep the existing behavior.
    inspected_details: dict[tuple[str, str], str] = field(default_factory=dict)
    blocked: set[tuple[str, str]] = field(default_factory=set)
    quotes: dict[str, dict] = field(default_factory=dict)
    carts: dict[str, dict] = field(default_factory=dict)
    payment: dict | None = None
    receipts: list[dict] = field(default_factory=list)  # positioned by the UI after each completed order
    pending: dict | None = None      # {"kind": "intent"|"funding"|"payment", ...} UI-სთვის
    events: list[dict] = field(default_factory=list)  # ჟურნალი UI-სთვის
    user_id: str = "u_demo"          # შესული მომხმარებელი (UI); ხელმოწერით ჩაიწერება intent მანდატში
    trusted: list[str] | None = None  # მომხმარებლის სანდო მაღაზიები (UI ბაზიდან); None: ყველა, რაც აგენტს აქვს
    removed_stores: set[str] = field(default_factory=set)
    bundle: dict | None = None       # ნაკრებზე თანხმობის შემდეგ: {quote_id, previous_intent} ახალი მიზნის დასტურამდე
    selected_offer: tuple[str, str] | None = None  # discussion only; never checkout approval
    quick_offer_keys: list[tuple[str, str]] = field(default_factory=list)
    recommendations: list[dict] = field(default_factory=list)  # ბოლო ძიების უსაფრთხო ბარათები
    saved_addresses: list[dict] = field(default_factory=list)  # UI ბაზიდან: [{address_id, recipient_ka, …}]
    chosen_address: dict | None = None  # მომხმარებელმა UI-ში აირჩია; propose_intent(use_saved_address) იყენებს
    ui_note: str | None = None          # UI-ში მომხდარი (მაგ. მისამართის შეცვლა): LLM შემდეგ შეტყობინებაში ნახავს
    # საიდუმლოები: მხოლოდ მეხსიერებაში, არ ინახება (ui/history.py) და LLM-ს არ ეჩვენება
    store_accounts: dict[str, str] = field(default_factory=dict, repr=False)  # merchant_id → მაღაზიის სესია
    card: dict | None = field(default=None, repr=False)  # {number, expiry, cvc, holder}; გადახდის შემდეგ იშლება
    invoice_html: str | None = field(default=None, repr=False)  # დროებითია; history.dump_session-ში არ იწერება
    order_actions: dict | None = field(default=None, repr=False)
    invoice_order_id: int | None = field(default=None, repr=False)  # რომელი შეკვეთისაა invoice_html

    def log(self, kind: str, **data) -> None:
        self.events.append({"kind": kind, **data})

    def require_intent(self) -> dict:
        if self.intent is None:
            raise ToolError("ჯერ საჭიროა მიზანი (propose_intent).")
        return self.intent

    @property
    def intent_status(self) -> str | None:
        return (self.intent or {}).get("state", {}).get("status")


def without_thinking(messages: list) -> list:
    """Remove old signed model internals without changing texts or tool call/result pairs."""
    out = []
    for message in messages:
        content = message.get("content")
        if message.get("role") == "assistant" and isinstance(content, list):
            blocks = [block for block in content
                      if (block.get("type") if isinstance(block, dict) else getattr(block, "type", None))
                      not in {"thinking", "redacted_thinking"}]
            if not blocks:
                continue
            if len(blocks) != len(content):
                message = {**message, "content": blocks}
        out.append(message)
    return out


def default_llm() -> LLM:
    import anthropic
    client = anthropic.Anthropic()

    def call(system: str, messages: list, tools: list):
        return client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=system, messages=messages, tools=tools,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
    return call


class ShoppingAgent:
    def __init__(self, guard: Guard, merchants: Merchants, llm: LLM | None = None,
                 today: Callable[[], datetime] = lambda: datetime.now(UTC),
                 user_data: UserData | None = None, *, checkout_forms: bool = False):
        self.checkout_forms = checkout_forms
        self.guard, self.merchants = guard, merchants
        self.llm = llm or default_llm()
        self.today = today
        self.user_data = user_data
        self.tools = _tools(merchants.ids)
        if self.checkout_forms:  # „ჩქარა“ (საჭმელი, ყავა) და Crypto Shop
            self.tools.extend(service_tools.TOOLS)

        if self.checkout_forms:
            self.tools.append({
                "name": "request_checkout_details",
                "description": "მომხმარებელმა შეკვეთა მოისურვა: აჩვენე ერთი ფორმა არჩეული და get_product-ით შემოწმებული ნივთისთვის. მისამართი ან ტელეფონი ჩატში არ ჰკითხო. ჯერ არაფერი იყიდება.",
                "input_schema": {"type": "object", "additionalProperties": False, "properties": {
                    "merchant_id": {"type": "string", "enum": self.merchants.ids},
                    "sku": {"type": "string"},
                    "quantity": {"type": "integer", "minimum": 1, "maximum": 99},
                    "max_total_gel": {"type": "number", "description": "მხოლოდ მომხმარებლის უკვე ნათქვამი ბიუჯეტი, მიწოდებით"},
                    "size": {"type": "string"},
                    "color_preference_ka": {"type": "string"},
                }, "required": ["merchant_id", "sku"]},
            })

    # ---------- საჯარო API (UI) ----------

    async def send(self, s: Session, text: str) -> str:
        text, had_card = redact_cards(text)  # ბარათის ნომერი LLM-ს და ისტორიას არ უნდა მიაღწიოს
        last = s.messages[-1] if s.messages else {}
        normalized = " ".join(re.sub(r"[,.!?…]+", " ", text.casefold()).split())
        if (not s.pending and normalized in _NO_FOLLOWUP and last.get("role") == "assistant"
                and last.get("content") in (OFFER_SELECTED, _COMPARE_OFFER_SELECTED,
                                            _LEGACY_OFFER_QUESTION, _OFFER_DISCUSSION_CLOSED)):
            reply = _OFFER_DISCUSSION_CLOSED
            s.recommendations.clear()
            s.quick_offer_keys.clear()
            s.messages.extend([{"role": "user", "content": text},
                               {"role": "assistant", "content": reply}])
            return reply
        if had_card:
            s.log("card_in_chat_redacted")
            text += "\n[UI] მომხმარებელმა ჩატში ბარათის ნომერი დაწერა, ის დაიფარა. უთხარი: ბარათი მხოლოდ ფორმაში."
        if not had_card and "?" not in text and self.checkout_method_options(s):
            words = normalized.replace("-", " ")
            methods = {
                "სოლანათი": "solana_devnet", "სოლანით": "solana_devnet", "solana ით": "solana_devnet",
                "solana თი": "solana_devnet", "solana devnet ით": "solana_devnet",
                "ბარათით": "card_prepaid", "ბარათით წინასწარ": "card_prepaid",
            }
            for clean in (" მინდა გადახდა", " გადავიხდი", " გადამახდევინე", " გადაიხადე"):
                if words.endswith(clean):
                    words = words.removesuffix(clean)
                    break
            words = words.removeprefix("გადავიხდი ").removeprefix("გადაიხადე ")
            if (method := methods.get(words)) and method in self.checkout_method_options(s):
                reply = await self.change_checkout_method(s, method, s.require_intent()["id"])
                s.messages.extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
                return reply
        budget_pending = s.pending and s.pending["kind"] == "budget_confirm"
        budget_yes = normalized in {"მაწყობს", "კი მაწყობს", "დიახ მაწყობს", "კარგი მაწყობს", "ვადასტურებ"} and "?" not in text
        offer = s.pending if budget_pending else self._legacy_budget_offer(s) if budget_yes and not s.pending else None
        if offer:
            if budget_yes:
                reply = await self._confirm_budget(s, offer)
            elif normalized in {"არა", "არ მაწყობს", "გააუქმე", "არა მადლობა"}:
                s.pending = None
                reply = "კარგი, ამ თანხით შეკვეთას არ გავაგრძელებ."
            else:
                return self._budget_question(s, offer)
            s.messages.extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
            return reply
        if not had_card and solana_store_demo_enabled() and self.checkout_forms:
            from .solana_demo_planner import checkout_quantity, fallback_query, pen_demo_planner, refers_to_selection
            if (s.pending or {}).get("kind") == "solana_quote":
                yes = {"კი", "დიახ", "კი გადავიხადო", "ვადასტურებ", "მაწყობს", "კი მაწყობს", "გადაიხადე"}
                no = {"არა", "არ მაწყობს", "გააუქმე", "აღარ მინდა", "არა მადლობა"}
                if "?" not in text and normalized in yes | no:
                    reply = await self.confirm_devnet_quote(s, normalized in yes, s.pending["quote_id"])
                    s.messages.extend([{"role": "user", "content": text},
                                       {"role": "assistant", "content": reply}])
                    return reply
                return "ნაჩვენები შეკვეთისთვის აირჩიეთ „კი, გადავიხადო“ ან „არა“."
            if self.llm is pen_demo_planner and not s.pending:
                quantity = checkout_quantity(text)
                query = fallback_query(text)
                if (quantity is not None and query is None and s.selected_offer
                        and refers_to_selection(text)
                        and s.intent_status not in {"active", "awaiting_funds"}):
                    mid, sku = s.selected_offer
                    product = await self._get_product(s, mid, sku)
                    if self._catalog_candidate(s, mid, product):
                        if needs_account(mid) and mid not in s.store_accounts:
                            self._store_connection(s, mid, sku)
                            s.pending["demo_quantity"] = quantity
                            kind = "store_connection"
                        else:
                            self._checkout_details(s, mid, sku, {"quantity": quantity})
                            kind = "checkout_details"
                        reply = PENDING_TEXT[kind]
                        s.messages.extend([{"role": "user", "content": text},
                                           {"role": "assistant", "content": reply}])
                        return reply
                if query and s.intent_status not in {"active", "awaiting_funds"}:
                    s.selected_offer, s.ui_note = None, None
                    return await self._named_catalog_preview(s, text, query)
        if self.checkout_forms and not had_card:
            repeat_pending = s.pending and s.pending["kind"] == "repeat_confirm"
            if repeat_pending:
                if normalized in {"კი", "დიახ", "კი ვიყიდო", "ვადასტურებ", "მაწყობს", "იყიდე"} and "?" not in text:
                    reply = await self.confirm_repeat_purchase(s, True, s.pending["quote_id"])
                elif normalized in {"არა", "არ მაწყობს", "გააუქმე", "აღარ მინდა", "არა მადლობა"} or reorder.detect(text).action == "decline":
                    reply = await self.confirm_repeat_purchase(s, False, s.pending["quote_id"])
                elif reorder.is_candidate(text):
                    s.pending = None
                    reply = await self._handle_repeat_intent(s, text)
                else:
                    reply = "ნაჩვენები შეკვეთის დასადასტურებლად აირჩიეთ „კი, ვიყიდო“ ან „არა“."
                if reply:
                    s.messages.extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
                    return reply
            elif not s.pending and (self._same_order_command(s, text) or reorder.is_candidate(text)):
                reply = await self._handle_repeat_intent(s, text)
                if reply:
                    s.recommendations.clear()
                    s.quick_offer_keys.clear()
                    s.messages.extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
                    return reply
        s.recommendations.clear()
        if s.ui_note:
            text, s.ui_note = f"{s.ui_note}\n{text}", None
        if jury_mode() and not s.messages and _bare_thermos_request(text):
            s.messages.extend([{"role": "user", "content": text},
                               {"role": "assistant", "content": THERMOS_QUESTION}])
            return THERMOS_QUESTION
        if jury_mode() and not s.intent and not s.pending and callable(getattr(self.merchants, "call", None)):
            previous = s.messages[-1] if s.messages else {}
            if previous.get("role") == "assistant" and previous.get("content") == THERMOS_QUESTION:
                preferences = _thermos_preferences(text)
                if preferences is not None:
                    return await self.quick_thermos_search(s, text, preferences=preferences)
            trouser_scope = _simple_trouser_request(text)
            if trouser_scope is None and _trouser_scope(text) is None:
                trouser_scope = _turn_trouser_scope(s.messages, text)
            if trouser_scope is not None and all(trouser_scope):
                return await self._named_catalog_preview(s, text, "მამაკაცის კლასიკური შარვალი",
                                                         trouser_scope=trouser_scope)
            query = _photo_browse_query(text)
            if query is not None:
                return await self._named_catalog_preview(s, text, query)
        s.messages.append({"role": "user", "content": text})
        return await self._run(s)

    def _budget_offer(self, s: Session, cart_id: str) -> dict | None:
        """A local demo can offer a new exact ceiling; the old signed limit is never bypassed."""
        old = s.intent or {}
        cart = s.carts.get(cart_id) or {}
        c = old.get("constraints") or {}
        total, limit = cart.get("total") or {}, c.get("max_total") or {}
        high, low = total.get("amount_minor"), limit.get("amount_minor")
        rows = cart.get("items") or []
        if (not self.checkout_forms or not jury_mode() or os.getenv("TBC_MODE") != "mock"
                or os.getenv("PAYMENT_MODE", "") not in {"", "mock"} or site_url("store_main") != "http://127.0.0.1:8000"
                or s.intent_status != "active" or old.get("user_id") != s.user_id or not old.get("approved_by")
                or not old.get("ship_to") or cart.get("intent_id") != old.get("id")
                or (cart.get("merchant") or {}).get("id") != "store_main" or "store_main" not in self.allowed(s)
                or len(rows) != 1 or (s.payment or {}).get("cart_id") == cart_id
                or total.get("currency") != "GEL" or limit.get("currency") != "GEL"
                or type(high) is not int or type(low) is not int or not 0 < low < high <= 100000000):
            return None
        hints = c.get("item_hints") or {}
        if (not hints.get("product_details_hash") or hints.get("product_sku") != rows[0].get("sku")
                or c.get("payment_method") not in {"card_prepaid", "cash_on_delivery"}):
            return None
        return {"kind": "budget_confirm", "cart_id": cart_id, "intent_id": old["id"], "total": high}

    @staticmethod
    def _budget_question(s: Session, offer: dict) -> str:
        cart = s.carts[offer["cart_id"]]
        limit = s.require_intent()["constraints"]["max_total"]["amount_minor"]
        delivery = cart["shipping"]["amount"]["amount_minor"]
        return (f"შეკვეთის ჯამი **{offer['total'] / 100:g} ₾**-ია, აქედან მიწოდება {delivery / 100:g} ₾. "
                f"თქვენი ლიმიტია {limit / 100:g} ₾. თუ ეს ჯამი გაწყობთ, დაადასტურეთ ქვემოთ.")

    def _legacy_budget_offer(self, s: Session) -> dict | None:
        """Recover only a previously disclosed amount from the latest genuine budget-only block."""
        if not s.messages:
            return None
        latest = next((m.get("content") for m in reversed(s.messages) if m.get("role") == "assistant"), "")
        if isinstance(latest, list):
            latest = " ".join((b.get("text", "") if isinstance(b, dict) else getattr(b, "text", ""))
                              for b in latest)
        if not isinstance(latest, str) or not re.search("ბიუჯეტ|ლიმიტ", latest):
            return None
        for event in reversed(s.events):
            if event.get("kind") != "tool" or event.get("name") != "request_payment":
                continue
            out = event.get("output") or {}
            if out.get("status") != "blocked" or set(out.get("reason_codes") or []) != {"OVER_BUDGET"}:
                return None
            offer = self._budget_offer(s, (event.get("input") or {}).get("cart_id", ""))
            if offer and any(round(float(m[1].replace(",", ".")) * 100) == offer["total"]
                             for m in _BUDGET.finditer(latest)):
                return offer
            return None
        return None

    def _finish_approved_budget_payment(self, s: Session, cart_id: str) -> str:
        try:
            outcome = self._request_payment(s, cart_id)
        except (ToolError, httpx.HTTPError, ExceptionGroup, KeyError, ValueError):
            return "გადახდის შედეგი ვერ დავადასტურე. ხელახლა ცდამდე შეამოწმეთ შეკვეთები მაღაზიაში."
        finally:
            s.card = None
        if outcome["status"] in ORDER_DONE:
            order_id = (s.payment or {}).get("order_id")
            s.invoice_html = s.invoice_order_id = s.order_actions = None
            return f"შეკვეთა გაფორმდა: {order_id}."
        if outcome["status"] == "requires_human":
            return PENDING_TEXT["payment"]
        if outcome["status"] == "needs_card":
            s.pending["approved_budget"] = True
            return "ახალი ჯამი დადასტურებულია. დარჩა მხოლოდ გადახდის ბარათის არჩევა."
        return "შეკვეთა ვერ გაფორმდა. გადახდას ავტომატურად აღარ გავიმეორებ."

    async def confirm_budget_choice(self, s: Session, offer: dict, approve: bool) -> str:
        if (s.pending != offer or offer.get("kind") != "budget_confirm"
                or self._budget_offer(s, offer.get("cart_id", "")) != offer):
            raise ToolError("ეს თანხა აღარ არის აქტიური. გადახდა არ გაგზავნილა.")
        return await self.send(s, "მაწყობს" if approve else "არ მაწყობს")

    async def _confirm_budget(self, s: Session, offer: dict) -> str:
        if self._budget_offer(s, offer["cart_id"]) != offer:
            s.pending = None
            return "ეს შეთავაზება აღარ არის აქტიური. არაფერი შემიკვეთავს."
        old = s.require_intent()
        cart = s.carts[offer["cart_id"]]
        item = cart["items"][0]
        size = (item.get("attributes") or {}).get("size")
        mid, sku = "store_main", item["sku"]
        constraints = {**old["constraints"], "max_total": cart["total"]}
        prior_card = None
        for event in reversed(s.events):
            if event.get("kind") == "card_added":
                prior_card = event.get("last4")
                break
            if event.get("kind") == "intent_approved":
                if event.get("intent_id") == old["id"]:
                    prior_card = event.get("demo_last4")
                break
        lookup = getattr(self.user_data, "repeat_demo_card", None)
        card = (lookup(s.user_id, prior_card) if constraints["payment_method"] == "card_prepaid"
                and prior_card and callable(lookup) else None)
        draft_id = None
        keep_new = False
        s.pending = None
        try:
            live_old = self.guard.get_mandate(old["id"])
            if (live_old.get("state", {}).get("status") != "active"
                    or any(live_old.get(k) != old.get(k) for k in ("user_id", "ship_to", "constraints", "approved_by"))):
                return "წინა მანდატი აღარ დასტურდება. არაფერი შემიკვეთავს."
            s.intent = self.guard.propose_intent({"user_id": s.user_id, "ship_to": old["ship_to"],
                                                "natural_language_ka": old["natural_language_ka"],
                                                "constraints": constraints, "hitl_policy": old["hitl_policy"],
                                                "trace_id": old["trace_id"]})
            draft_id = s.intent["id"]
            quote = await self._create_quote(s, {"merchant_id": mid, "sku": sku,
                                                  "quantity": item["quantity"], "size": size})
            rows = quote["items"]
            if (quote.get("merchant_id") != mid or quote.get("total") != cart["total"]
                    or (quote.get("shipping") or {}).get("amount") != cart["shipping"]["amount"]
                    or len(rows) != 1 or rows[0].get("size") != size
                    or any(rows[0].get(k) != item.get(k) for k in ("sku", "quantity", "unit_price"))):
                return "თანხმობის შემდეგ ფასი ან შეკვეთის პირობები შეიცვალა. არაფერი შემიკვეთავს."
            s.intent = self.guard.approve_intent(draft_id, method="test")
            if s.intent_status != "active":
                return "განახლებული მანდატი ვერ დადასტურდა. არაფერი შემიკვეთავს."
            signed = self._request_cart(s, quote["quote_id"])
            if signed["status"] != "signed":
                return "განახლებული კალათა ვერ დადასტურდა. არაფერი შემიკვეთავს."
            new_cart = s.carts[signed["cart_id"]]
            if ((new_cart.get("merchant") or {}).get("id") != mid or new_cart.get("total") != cart["total"]
                    or new_cart.get("items") != cart["items"]
                    or any(new_cart["shipping"].get(k) != cart["shipping"].get(k) for k in ("address", "amount"))):
                return "ხელმოწერილი კალათის პირობები შეიცვალა. არაფერი შემიკვეთავს."
            self.guard.revoke(old["id"])
            s.log("budget_increase_approved", old_intent_id=old["id"], intent_id=draft_id,
                  amount_minor=offer["total"], currency="GEL")
            keep_new = True
            s.card = card
            return self._finish_approved_budget_payment(s, signed["cart_id"])
        except (ToolError, httpx.HTTPError, ExceptionGroup, KeyError, ValueError):
            return "იმავე პირობებით შეკვეთის გაგრძელება ვერ დადასტურდა. არაფერი შემიკვეთავს."
        finally:
            s.card = None
            if not keep_new:
                s.intent = old
                if draft_id:
                    try:
                        self.guard.revoke(draft_id, missing_ok=True)
                    except (ToolError, httpx.HTTPError):
                        pass

    @staticmethod
    def _same_order_command(s: Session, text: str) -> bool:
        """Accept explicit repeat commands in either word order, bound to the previous item."""
        if not re.fullmatch(r'[ა-ჰ\s,.!„“"…]+', text.casefold()):
            return False  # no questions, numeric overrides, links or new terms
        words = " ".join(re.findall(r"[ა-ჰ]+", text.casefold())).replace("ტერმოს", "თერმოს")
        words = re.sub(r"^(?:კაი|კარგი|გთხოვ) ", "", words)
        words = words.removesuffix(" გთხოვ")
        if re.fullmatch(r"(?:იგივე|ბოლო|წინა) შეკვეთა გაიმეორე|გაიმეორე (?:იგივე|ბოლო|წინა) შეკვეთა", words):
            return True
        cart = s.carts.get((s.payment or {}).get("cart_id")) or {}
        items = cart.get("items") or []
        title = str(items[0].get("title_ka") or "") if len(items) == 1 else ""
        title = " ".join(re.findall(r"[ა-ჰ]+", title.casefold())).replace("ტერმოს", "თერმოს")
        names = ["ნივთი", "შეკვეთა"]
        if title:
            names.append(re.escape(title))
        reference = rf"იგივე(?: (?:{'|'.join(names)}))?"
        if title:
            reference += rf"|(?:ეგეთი|ასეთი) {re.escape(title)}"
        same = rf"(?:ზუსტად )?(?:{reference})(?: ზუსტად)?"
        verb = r"(?:იყიდე|მიყიდე|შემიძინე|შეუკვეთე|შემიკვეთე|შემომიკვეთე)"
        again = r"(?:(?:მეორე|კიდევ ერთი|კიდევ) )?"
        return bool(re.fullmatch(
            rf"{again}{verb} {again}{same}|"
            rf"{again}{same} (?:მინდა (?:და )?)?{verb}|"
            rf"{again}მინდა {same} (?:და )?{verb}",
            words,
        ))

    def dismiss_redundant_repeat_form(self, s: Session, visible_chat: list[tuple[str, str]]) -> None:
        """Dismiss a legacy unsubmitted duplicate form, without replaying the old command."""
        pending, payment = s.pending or {}, s.payment or {}
        if (not self.checkout_forms or pending.get("kind") != "checkout_details"
                or payment.get("status") not in ORDER_DONE or s.intent_status != "consumed"
                or len(visible_chat) < 2 or visible_chat[-1] != ("assistant", PENDING_TEXT["checkout_details"])):
            return
        role, text = visible_chat[-2]
        cart = s.carts.get(payment.get("cart_id")) or {}
        items = cart.get("items") or []
        if (role == "user" and len(items) == 1
                and pending.get("sku") == items[0].get("sku")
                and pending.get("merchant_id") == (cart.get("merchant") or {}).get("id")
                and self._same_order_command(s, text)):
            s.pending = None

    @staticmethod
    def _repeat_key(payment: dict) -> str | None:
        return next((f"{field}:{payment[field]}" for field in ("payment_id", "cart_id", "order_id")
                     if payment.get(field)), None)

    def _repeat_receipts(self, s: Session) -> list[dict]:
        entries = [row["payment"] for row in s.receipts if isinstance(row.get("payment"), dict)]
        if s.payment:
            entries.append(s.payment)
        unique = {p.get("cart_id"): p for p in entries if p.get("cart_id")}
        if s.payment and s.payment.get("cart_id") in unique:
            current = s.payment["cart_id"]
            unique[current] = unique.pop(current)
        return [p for p in reversed(tuple(unique.values())) if p.get("status") in ORDER_DONE
                and len((s.carts.get(p.get("cart_id")) or {}).get("items") or []) == 1]

    async def _handle_repeat_intent(self, s: Session, text: str) -> str | None:
        plan = reorder.detect(text)
        receipts = self._repeat_receipts(s)
        exact = self._same_order_command(s, text)
        if plan.action == "decline":
            return "კარგი, შეკვეთას არ გავიმეორებ."
        if plan.action == "changed":
            return "სხვა მისამართით ან გადახდის გზით ზუსტი გამეორება არ ხდება. არაფერი შემიკვეთავს."
        if not receipts:
            return "ამ საუბარში გასამეორებელი დასრულებული შეკვეთა ვერ ვიპოვე." if exact else None
        if plan.action == "unclear":
            return "რამდენი ცალი გსურთ ამ ახალ შეკვეთაში?"
        titles = [s.carts[p["cart_id"]]["items"][0]["title_ka"] for p in receipts]
        value_tokens = set(reorder.words(text).split())
        scores = [sum(any(len(word) >= 3 and term[:4] == word[:4] for word in value_tokens)
                      for term in reorder.title_tokens(title)) for title in titles]
        max_score = max(scores, default=0)
        matches = [i for i, score in enumerate(scores) if score == max_score and score] if max_score else []
        sku_at = lambda index: s.carts[receipts[index]["cart_id"]]["items"][0]["sku"]
        if len({sku_at(i) for i in matches}) > 1:
            return "რომელი ნივთი იგულისხმეთ? აირჩიეთ შესაბამის ქვითარზე „იგივე კიდევ ვიყიდო“."
        picked = matches[0] if matches else 0
        if len({sku_at(i) for i in range(len(receipts))}) > 1 and not matches and not exact and "იგივე" not in value_tokens:
            return "რომელი ნივთი გსურთ? შეგიძლიათ შესაბამის ქვითარზე დააჭიროთ „იგივე კიდევ ვიყიდო“."

        if re.search(r"(?:მისამართ|ბარათ|ფერი|ზომა|კურიერ|მიტანა\s+სხვა|ხვალ|ზეგ|უფასო|შაბათს|კვირას)[ა-ჰ]*", text) and plan.action != "quote":
            return "წინა შეკვეთას უცვლელი პირობებით ვიმეორებ. თუ სხვა პირობა გინდა, არაფერი შემიკვეთავს."
        # Clear phrases/quantities take the fast path. The model handles the remaining Georgian phrasing,
        # but exclusively as read-only interpretation; it cannot grant checkout authority.
        semantic = not exact and (plan.action == "semantic"
                                  or (not (matches or "იგივე" in value_tokens or plan.quantity is not None))
                                  or (plan.quantity is None and any(t.startswith("ცალ") for t in value_tokens)))
        if semantic:
            latest = [{"receipt": i + 1, "title": title[:100]} for i, title in enumerate(titles[:6])]
            if len(text) > 300 or re.search(r"\d{7,}", text):
                return "შეკვეთის გასამეორებლად აირჩიეთ ქვითარი და მიუთითეთ რაოდენობა."
            try:
                data = await asyncio.to_thread(reorder.interpret_with_model, self.llm, text, latest)
            except Exception:  # classification failure never starts an order
                return "ზუსტად ვერ გავიგე, რა გსურთ გაიმეოროთ. აირჩიეთ ქვითარზე „იგივე კიდევ ვიყიდო“."
            if data["action"] == "decline":
                return "კარგი, შეკვეთას არ გავიმეორებ."
            if data["action"] == "unrelated":
                return None
            n = data.get("receipt")
            if data["action"] == "clarify" or (n is not None and (type(n) is not int or not 1 <= n <= len(latest))):
                return "რომელი ნივთი და რამდენი ცალი გსურთ? ჯერ არაფერი შემიკვეთავს."
            if n is not None:
                proposed = n - 1
                if matches and proposed not in matches:
                    return "რომელი ნივთი იგულისხმეთ? ჯერ არაფერი შემიკვეთავს."
                picked = proposed
            parsed_qty = data.get("quantity")
            if type(parsed_qty) is not int or not 1 <= parsed_qty <= 99:
                parsed_qty = None
            plan = reorder.RepeatIntent("quote" if plan.action == "quote" else data["action"],
                                        plan.quantity or parsed_qty,
                                        plan.total_quantity or data.get("quantity_means_total") is True,
                                        plan.cap_minor)
        key = self._repeat_key(receipts[picked])
        qty = plan.quantity
        if qty is not None and plan.total_quantity:
            already = sum(s.carts[p["cart_id"]]["items"][0]["quantity"] for p in receipts
                          if s.carts[p["cart_id"]]["items"][0]["sku"] == sku_at(picked))
            qty -= already
            if qty < 1:
                return "ამ ნივთის თქვენ მიერ მითითებული საერთო რაოდენობა უკვე შეკვეთილია. დამატებით არაფერი შემიკვეთავს."
        if plan.action == "quote":
            return await self._repeat_last_order(s, receipt_key=key, requested_qty=qty, quote_only=True)
        if plan.action not in {"buy", "semantic"} and not exact:
            return None
        bounded = reorder.bounded_command_prefix(text) if plan.cap_minor is not None and plan.direct else None
        explicit_cap = plan.cap_minor if bounded and self._same_order_command(s, bounded) else None
        if "თუ" in value_tokens and explicit_cap is None:
            return "ეს დამატებითი პირობა ვერ დავადასტურე. არაფერი შემიკვეთავს."
        return await self._repeat_last_order(
            s, receipt_key=key, requested_qty=qty, cap_minor=plan.cap_minor,
            preview=not (exact or explicit_cap is not None), explicit_same=exact,
            source_explicit=bool(matches),
        )

    async def prepare_repeat_from_receipt(self, s: Session, receipt_key: str) -> str:
        if s.pending:
            return "ჯერ დაასრულეთ მიმდინარე შეკვეთა."
        return await self._repeat_last_order(s, receipt_key=receipt_key, preview=True, source_explicit=True)

    async def confirm_repeat_purchase(self, s: Session, approved: bool, quote_id: str | None = None) -> str:
        p = s.pending or {}
        if p.get("kind") != "repeat_confirm" or not quote_id or p.get("quote_id") != quote_id:
            return "ეს შეთავაზება აღარ არის აქტიური. არაფერი შემიკვეთავს."
        s.pending = None  # consume before any await; a second click cannot use this quote
        if not approved:
            return "განმეორებითი შეკვეთა გაუქმდა. არაფერი შემიკვეთავს."
        try:
            if datetime.fromisoformat(p["expires_at"]) <= self.today():
                return "ფასის შეთავაზებას ვადა გაუვიდა. არაფერი შემიკვეთავს."
        except (KeyError, TypeError, ValueError):
            return "ფასის შეთავაზება ვეღარ დადასტურდა. არაფერი შემიკვეთავს."
        return await self._repeat_last_order(s, receipt_key=p["receipt_key"], requested_qty=p["quantity"],
                                             expected=p, source_explicit=True)

    async def _repeat_last_order(self, s: Session, *, receipt_key: str | None = None,
                                 requested_qty: int | None = None, cap_minor: int | None = None,
                                 preview: bool = False, quote_only: bool = False, explicit_same: bool = True,
                                 source_explicit: bool = False, expected: dict | None = None) -> str:
        """Verify latest terms. Only exact instructions, a known cap or a quote-bound Yes can pay."""
        mid = "store_main"
        if (not self.checkout_forms or not jury_mode() or os.getenv("TBC_MODE") != "mock"
                or os.getenv("PAYMENT_MODE", "") not in {"", "mock"} or site_url(mid) != "http://127.0.0.1:8000"):
            return "გამეორება მხოლოდ ლოკალურ სატესტო მაღაზიაშია ხელმისაწვდომი. არაფერი შემიკვეთავს."
        if s.intent_status in {"active", "awaiting_funds"} or s.pending:
            return "ჯერ დაასრულეთ მიმდინარე შეკვეთა. დამატებით არაფერი შემიკვეთავს."
        latest = s.payment or {}
        original_intent, original_trace = s.intent, s.trace_id
        p = next((p for p in self._repeat_receipts(s) if self._repeat_key(p) == receipt_key), {}) if receipt_key else latest
        cart = s.carts.get(p.get("cart_id")) or {}
        items = cart.get("items") or []
        if len(items) != 1 or not cart.get("intent_id") or (cart.get("merchant") or {}).get("id") != mid:
            return "გასამეორებელი დასრულებული შეკვეთა ვერ დავადასტურე. ახალი შეკვეთა არ გაფორმებულა."
        old = original_intent or {}
        draft_id = None
        pay_started = False
        keep_new = False
        offered = None
        try:
            if cart["intent_id"] != old.get("id"):
                old = self.guard.get_mandate(cart["intent_id"])
            if (old.get("user_id") != s.user_id or not old.get("approved_by") or not old.get("ship_to")
                    or old.get("state", {}).get("status") != "consumed"):
                return "წინა შეკვეთის მანდატი ვერ დავადასტურე. არაფერი შემიკვეთავს."
            if self._repeat_key(p) != self._repeat_key(latest):
                historical = self.guard.payment_status(p["payment_id"])
                if historical.get("cart_id") != p.get("cart_id") or historical.get("order_id") != p.get("order_id"):
                    return "ამ ქვითრის გადახდა ვერ დავადასტურე. არაფერი შემიკვეთავს."
                p = historical
            c = old.get("constraints") or {}
            hints = c.get("item_hints") or {}
            method = c.get("payment_method")
            prior_total = cart.get("total") or {}
            if (p.get("status") not in ORDER_DONE or not p.get("order_id") or p.get("amount") != prior_total
                    or (p.get("provider") or {}).get("mode") != "merchant"
                    or mid not in self.allowed(s) or method not in payment_methods(mid)
                    or (p["status"] == "pay_on_delivery") != (method == "cash_on_delivery")):
                return "წინა შეკვეთა ან გადახდის გზა აღარ დასტურდება. არაფერი შემიკვეთავს."
            item = items[0]
            sku, qty = item.get("sku"), item.get("quantity") if requested_qty is None else requested_qty
            order_id = (p.get("provider") or {}).get("store_order_id")
            if not source_explicit and ((s.selected_offer and s.selected_offer != (mid, sku)) or any(
                    (offer.get("merchant_id"), offer.get("sku")) != (mid, sku) for offer in s.recommendations)):
                return "სხვა ნივთიც განვიხილეთ. აირჩიეთ სასურველი ქვითარი. არაფერი შემიკვეთავს."
            if (sku != hints.get("product_sku") or type(qty) is not int or not 1 <= qty <= 99
                    or type(order_id) is not int or not hints.get("product_details_hash")):
                return "წინა შეკვეთის ზუსტი ნივთი ვერ დავადასტურე. არაფერი შემიკვეთავს."
            options = await self.merchants.order_options(mid, s.store_accounts[mid], order_id)
            if options.get("status") not in {"new", "confirmed", "shipped", "delivering", "delivered"}:
                return "წინა შეკვეთა დაკავშირებულ ანგარიშზე ვერ დავადასტურე. არაფერი შემიკვეთავს."
            product = await self._get_product(s, mid, sku)
            if not self._catalog_candidate(s, mid, product) or _detail_hash(product) != hints["product_details_hash"]:
                return "ნივთის დეტალები შეიცვალა ან აღარ არის ხელმისაწვდომი. არაფერი შემიკვეთავს."
            stock = product.get("stock")
            if type(stock) is int and stock < qty:
                return f"მარაგში {qty} ცალი არ არის. რაოდენობა არ შემიცვლია და არაფერი შემიკვეთავს."
            size = (item.get("attributes") or {}).get("size")
            new_hints = {**hints, "requested_quantity": str(qty)}
            s.intent = {**old, "constraints": {**c, "item_hints": new_hints, "max_items": qty}}
            fresh = await self._create_quote(s, {"merchant_id": mid, "sku": sku, "quantity": qty, "size": size})
            rows = fresh["items"]
            fee = fresh["shipping"]["amount"]
            total = fresh["total"]
            minor = total.get("amount_minor")
            if (fresh.get("merchant_id") != mid or len(rows) != 1 or rows[0].get("sku") != sku
                    or rows[0].get("size") != size or rows[0].get("quantity") != qty
                    or total.get("currency") != "GEL" or fee.get("currency") != "GEL"
                    or type(minor) is not int or not 0 < minor <= 100000000):
                return f"მაღაზიამ {qty} ცალი ამ პირობებით ვერ დაადასტურა. არაფერი შემიკვეთავს."
            priced = {"kind": "repeat_confirm", "receipt_key": self._repeat_key(p), "quote_id": fresh["quote_id"],
                      "quantity": qty, "title": item["title_ka"], "total": total, "shipping": fee,
                      "unit_price": rows[0]["unit_price"], "expires_at": fresh["expires_at"], "sku": sku}
            amount_text = f"{qty} ცალი, ჯამში **{minor / 100:g} ₾**, მიწოდება {fee['amount_minor'] / 100:g} ₾ ჩათვლით."
            if quote_only:
                return amount_text + " არაფერი შემიკვეთავს."
            if cap_minor is not None and minor > cap_minor:
                return amount_text + f" ეს {cap_minor / 100:g} ₾-იან ლიმიტს აჭარბებს. არაფერი შემიკვეთავს."
            same = (qty == item["quantity"] and total == prior_total and rows[0]["unit_price"] == item["unit_price"]
                    and fee == (cart.get("shipping") or {}).get("amount"))
            if expected:
                if any(priced.get(k) != expected.get(k) for k in ("receipt_key", "sku", "quantity", "total", "shipping", "unit_price")):
                    return "დადასტურების შემდეგ ფასი ან რაოდენობა შეიცვალა. არაფერი შემიკვეთავს."
            elif preview or (cap_minor is None and not (explicit_same and same)):
                offered = priced
                return ("ახალი შეკვეთა არ გაფორმებულა. " if not same else "") + amount_text + " დავადასტუროთ?"
            card = None
            if method == "card_prepaid":
                lookup = getattr(self.user_data, "repeat_demo_card", None)
                card = lookup(s.user_id, p.get("card_last4")) if callable(lookup) and p.get("card_last4") else None
                if not card:
                    return "წინა სატესტო ბარათი აღარ დასტურდება. სხვა ბარათი არ გამომიყენებია და არაფერი შემიკვეთავს."
            s.intent = self.guard.propose_intent({"user_id": s.user_id, "ship_to": old["ship_to"],
                                                "natural_language_ka": f"წინა შეკვეთის გამეორება {p['order_id']}",
                                                "constraints": {**c, "item_hints": new_hints, "max_items": qty,
                                                                "max_total": total,
                                                                "allowed_merchants": [mid],
                                                                "deliver_by": None}})
            draft_id = s.intent["id"]
            s.trace_id = s.intent["trace_id"]
            s.intent = self.guard.approve_intent(draft_id, method="test")
            if s.intent_status != "active":
                return "წინა გადახდის გზით გაგრძელება ვერ დადასტურდა. არაფერი შემიკვეთავს."
            s.log("repeat_order_authorized", previous_order=p["order_id"], intent_id=draft_id, quantity=qty)
            signed = self._request_cart(s, fresh["quote_id"])
            if signed["status"] != "signed":
                return "ახალი კალათა ვერ დადასტურდა. არაფერი შემიკვეთავს."
            signed_cart = s.carts[signed["cart_id"]]
            signed_rows = signed_cart["items"]
            sh = signed_cart.get("shipping") or {}
            if ((signed_cart.get("merchant") or {}).get("id") != mid or signed_cart.get("total") != total
                    or len(signed_rows) != 1 or (signed_rows[0].get("attributes") or {}).get("size") != size
                    or any(signed_rows[0].get(k) != rows[0].get(k) for k in ("sku", "quantity", "unit_price"))
                    or sh.get("address") != old["ship_to"] or sh.get("amount") != fee):
                return "ხელმოწერილი კალათის პირობები შეიცვალა. არაფერი შემიკვეთავს."
            s.card = card
            pay_started = True
            outcome = self._request_payment(s, signed["cart_id"])
            if outcome["status"] in ORDER_DONE:
                keep_new = True
                s.invoice_html = s.invoice_order_id = s.order_actions = None
                return f"იგივე შეკვეთა გაფორმდა: {(s.payment or {}).get('order_id')}."
            if outcome["status"] == "requires_human":
                keep_new = True
                return PENDING_TEXT["payment"]
            return "შეკვეთა ვერ დადასტურდა. ავტომატურად ხელახლა არ გავიმეორებ."
        except (ToolError, httpx.HTTPError, ExceptionGroup, KeyError, ValueError):
            if pay_started:
                keep_new = True
                return "შეკვეთის შედეგი ვერ დავადასტურე. ხელახლა ცდამდე მაღაზიაში გადაამოწმეთ შეკვეთები."
            return "წინა პირობებით შეკვეთა ვერ გადავამოწმე. არაფერი შემიკვეთავს."
        finally:
            s.card = None
            if not keep_new:
                if draft_id:
                    try:
                        self.guard.revoke(draft_id, missing_ok=True)
                    except (ToolError, httpx.HTTPError):
                        pass
                s.intent, s.trace_id, s.pending = original_intent, original_trace, offered

    async def quick_thermos_search(self, s: Session, text: str, *,
                                   preferences: tuple[float | None, int | None] | None = None) -> str:
        """Preview real catalog offers, without the model, a mandate, or a checkout."""
        budget, volume = preferences or (None, None)
        mids = [mid for mid in self.merchants.ids if mid not in s.removed_stores
                and (mid in s.trusted if s.trusted is not None else MERCHANTS.get(mid, {}).get("default_trusted"))]

        async def read(mid: str) -> list[dict] | None:
            try:
                query = "თერმოსი ტერმოსი" if mid == "store_main" else "თერმოსი"
                args: dict = {"query_ka": query, "_trouser_scope": None}
                if budget is not None:
                    args["max_price_gel"] = budget
                rows = await asyncio.wait_for(self._search_catalog(s, mid, args), timeout=6)
            except (ToolError, httpx.HTTPError, ExceptionGroup, TimeoutError, ValueError, TypeError, KeyError):
                s.log("catalog_fallback_unavailable", merchant_id=mid)
                return None
            s.log("catalog_fallback_checked", merchant_id=mid)
            return [p for p in rows if self._catalog_candidate(s, mid, p) and re.search(
                r"(?:^|\W)[თტ]ერმოს(?:ი|ის|ები)?(?:$|\W)", str(p.get("title_ka") or "").casefold())]

        results = await asyncio.gather(*(read(mid) for mid in mids))

        def label(value: str) -> str:
            return re.sub(r"([\\`*_{}\[\]()<>!#|~])", r"\\\1", " ".join(value.split()))

        offers = []
        card_keys = []
        s.recommendations.clear()
        s.quick_offer_keys = []
        seen = set()
        for mid, rows in zip(mids, results):
            for product in rows or []:
                key = (mid, product["sku"])
                if key in seen:
                    continue
                seen.add(key)
                price = product.get("price")
                amount = price.get("amount_minor") if isinstance(price, dict) and price.get("currency") == "GEL" else None
                if budget is not None and (type(amount) is not int or amount < 0 or amount > round(budget * 100)):
                    continue
                capacity = _volume_ml(f"{product.get('title_ka', '')} {product.get('description_ka', '')}")
                if volume is not None and capacity is not None and capacity != volume:
                    continue
                if preferences is None and checkout_allowed(mid) and needs_account(mid):
                    s.quick_offer_keys.append(key)
                if type(amount) is int and amount >= 0:
                    lari, tetri = divmod(amount, 100)
                    price_label = f"{lari}.{tetri:02d} ₾" if tetri else f"{lari} ₾"
                else:
                    amount, price_label = None, "ფასი ვერ დადასტურდა"
                title = label(product["title_ka"])
                vendor = label(merchant_name(mid))
                url = product.get("url")
                own = public_site_url(mid)
                if isinstance(url, str) and own and not re.search(r"[\s<>\\]", url):
                    try:
                        target, origin = urlsplit(url), urlsplit(own)
                        if target.scheme in {"http", "https"} and (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                            title = f"[{title}](<{url}>)"
                    except ValueError:
                        pass
                uncertain = volume is not None and capacity is None
                note = " · მოცულობა მითითებული არ არის" if uncertain else ""
                offers.append((uncertain, amount is None, amount or 0, f"- **{title}** · {vendor} · {price_label}{note}"))
                card_keys.append((uncertain, amount is None, amount or 0, mid, product["sku"]))
        await self._set_recommendations(s, [(mid, sku) for _, _, _, mid, sku in sorted(card_keys)])
        if offers:
            heading = ("ზუსტი მოცულობა ვერ დავადასტურე. აი, ახლო ვარიანტები:" if all(o[0] for o in offers)
                       else "აი თერმოსები, რომლებიც ვიპოვე:")
            lines = [heading, "", *(line for _, _, _, line in sorted(offers)),
                     "", "მიტანის ფასი ამ თანხაში არ შედის."]
            if any(rows is None for rows in results):
                lines.append("ძიება ყველა მაღაზიაში ვერ დავასრულე.")
            reply = chr(10).join(lines)
        elif not mids:
            reply = "საძებნად სანდო მაღაზიები არ გაქვთ არჩეული."
        elif any(rows is None for rows in results):
            reply = "თერმოსი ვერ ვიპოვე. ძიება ყველა მაღაზიაში ვერ დავასრულე." if any(
                rows is not None for rows in results) else "ძიება ვერ დავასრულე. სცადეთ ცოტა ხანში."
        else:
            reply = "სანდო მაღაზიებში თერმოსი ვერ ვიპოვე."
        s.messages.extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
        return reply

    async def _named_catalog_preview(self, s: Session, text: str, query: str, *,
                                     trouser_scope: tuple[bool, bool] | None = None) -> str:
        if query == "თერმოსი":
            return await self.quick_thermos_search(s, text, preferences=(None, None))
        s.quick_offer_keys.clear()
        mids = [mid for mid in self.merchants.ids if self._trusted_recommendation_store(s, mid)]

        async def find(mid: str) -> list[tuple[str, str]] | None:
            try:
                rows = await asyncio.wait_for(self._search_catalog(
                    s, mid, {"query_ka": query, "_trouser_scope": trouser_scope}), timeout=5)
            except (ToolError, httpx.HTTPError, ExceptionGroup, TimeoutError, ValueError, TypeError, KeyError):
                return None
            return [(mid, row["sku"]) for row in rows if self._catalog_candidate(s, mid, row)
                    and (_matches_trouser_scope(row, trouser_scope) if trouser_scope else
                         _matches_browse_query(query, row))]

        results = await asyncio.gather(*(find(mid) for mid in mids))
        pairs = [key for rows in results for key in (rows or [])]
        pairs.sort(key=lambda pair: pair[0] != "store_main")
        await self._set_recommendations(s, pairs)
        if s.recommendations:
            reply = "აი, კატალოგში ნაპოვნი ვარიანტები. მონიშნეთ, რომლის განხილვაც გსურთ."
        elif not mids:
            reply = "საძებნად სანდო მაღაზიები არ გაქვთ არჩეული."
        elif all(rows is None for rows in results):
            reply = "კატალოგი ვერ შევამოწმე. გთხოვთ, ცოტა ხანში ისევ სცადოთ."
        else:
            reply = ("სანდო კატალოგებში მამაკაცის კლასიკური შარვალი ვერ ვიპოვე." if trouser_scope else
                     "თქვენი მოთხოვნის შესაბამისი ვარიანტი ვერ ვიპოვე.")
            if any(rows is None for rows in results):
                reply += " ყველა კატალოგის შემოწმება ვერ დავასრულე."
        s.messages.extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
        return reply

    async def quick_gift_search(self, s: Session, text: str) -> str:
        """Read up to three distinct gift examples from the actual demo merchant."""
        mid = "store_main"
        s.recommendations.clear()
        s.quick_offer_keys.clear()
        if not self._trusted_recommendation_store(s, mid):
            return "საძებნად ეს მაღაზია სანდოებში დამატებული არ არის."

        async def find(query: str, wanted: str) -> tuple[str, str] | None:
            try:
                rows = await asyncio.wait_for(self._search_catalog(s, mid, {"query_ka": query, "_trouser_scope": None}), timeout=6)
            except (ToolError, httpx.HTTPError, ExceptionGroup, TimeoutError, ValueError, TypeError, KeyError):
                s.log("catalog_fallback_unavailable", merchant_id=mid)
                return None
            for row in rows:
                if (self._catalog_candidate(s, mid, row)
                        and wanted in str(row.get("title_ka") or "").casefold()):
                    return mid, row["sku"]
            return None

        results = await asyncio.gather(find("თერმოსი ტერმოსი", "ერმოს"), find("ბლოკნოტი", "ბლოკნოტ"),
                                       find("კალამი", "კალამ"))
        await self._set_recommendations(s, [key for key in results if key is not None])
        count = len(s.recommendations)
        if count > 1:
            reply = f"სანდო მაღაზიაში {count} ვარიანტი ვიპოვე. მონიშნეთ, რომლის განხილვაც გსურთ."
        elif count == 1:
            reply = "სანდო მაღაზიაში ერთი ვარიანტი ვიპოვე. მონიშნეთ, თუ მისი განხილვა გსურთ."
        else:
            reply = "ამ პროდუქტებიდან ხელმისაწვდომი ვარიანტი ვერ დავადასტურე."
        s.messages.extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
        return reply

    def _trusted_recommendation_store(self, s: Session, mid: str) -> bool:
        return mid in self.merchants.ids and mid not in s.removed_stores and (
            mid in s.trusted if s.trusted is not None else bool(MERCHANTS.get(mid, {}).get("default_trusted")))

    @staticmethod
    def _catalog_photo(mid: str, images: Any) -> str | None:
        """Allow only registered merchant media paths; never use a model-supplied URL."""
        origin = site_url(mid)
        if not origin or not isinstance(images, list):
            return None
        try:
            target = urlsplit(origin)
            if target.scheme not in {"http", "https"} or not target.hostname or not target.netloc:
                return None
            if target.username is not None or target.password is not None or target.query or target.fragment:
                return None
        except ValueError:
            return None
        for path in images:
            if isinstance(path, str) and re.fullmatch(
                    r"/?(?:images|uploads)/products/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,149}\.(?:jpe?g|png|webp|avif|gif)",
                    path, re.IGNORECASE):
                return f"{public_site_url(mid)}/{path.lstrip('/')}"
        return None

    async def _fill_legacy_photos(self, s: Session, keys: list[tuple[str, str]]) -> None:
        """Keep older local MCP connectors compatible without restarting their in-memory quotes."""
        mid = "store_main"
        if not self._trusted_recommendation_store(s, mid):
            return
        missing = {int(sku[3:]): p for merchant, sku in keys if merchant == mid and re.fullmatch(r"MS-[0-9]{1,10}", sku)
                   and self._catalog_candidate(s, mid, p := s.products.get((mid, sku))) and "images" not in p}
        if not missing:
            return
        base = site_url(mid)
        try:
            u = urlsplit(base)
            if (u.scheme not in {"http", "https"} or u.hostname not in {"127.0.0.1", "localhost", "::1"}
                    or u.username is not None or u.password is not None or u.path or u.query or u.fragment):
                return
            async with httpx.AsyncClient(timeout=1.5, follow_redirects=False, trust_env=False) as client:
                response = await client.get(f"{base}/api/products")
                response.raise_for_status()
                data = response.json()
            rows = data.get("products", []) if isinstance(data, dict) else []
            for row in rows if isinstance(rows, list) else []:
                if not isinstance(row, dict) or type(row.get("id")) is not int or row.get("is_active") is False:
                    continue
                current = missing.get(row["id"])
                images = row.get("images")
                if current is not None and self._catalog_photo(mid, images):
                    current["images"] = [path for path in images[:8] if self._catalog_photo(mid, [path])]
        except (httpx.HTTPError, ValueError):
            pass  # no image is better than a guessed photo or an extra checkout-path failure

    async def _set_recommendations(self, s: Session, keys: list[tuple[str, str]]) -> None:
        await self._fill_legacy_photos(s, keys)
        cards = []
        for mid, sku in dict.fromkeys(keys):
            if (mid, sku) == s.selected_offer:
                continue
            product = s.products.get((mid, sku))
            if not self._trusted_recommendation_store(s, mid) or not self._catalog_candidate(s, mid, product):
                continue
            title = product.get("title_ka")
            if not isinstance(title, str) or not title.strip():
                continue
            price = product.get("price")
            amount = price.get("amount_minor") if isinstance(price, dict) and price.get("currency") == "GEL" else None
            cards.append({"merchant_id": mid, "sku": sku, "title_ka": " ".join(title.split())[:150],
                          "amount_minor": amount if type(amount) is int and amount >= 0 else None,
                          "photo": self._catalog_photo(mid, product.get("images"))})
            if len(cards) >= 3:
                break
        s.recommendations = cards

    async def select_recommendation(self, s: Session, mid: str, sku: str) -> str:
        """Save a user's interest in a current offer, not approval to place an order."""
        if (s.pending or (mid, sku) == s.selected_offer or not self._trusted_recommendation_store(s, mid)
                or not any(card["merchant_id"] == mid and card["sku"] == sku for card in s.recommendations)):
            raise ToolError("ეს ვარიანტი მიმდინარე შეთავაზებებში არ არის.")
        product = await self._get_product(s, mid, sku)
        if not self._catalog_candidate(s, mid, product):
            s.recommendations = [card for card in s.recommendations
                                 if (card["merchant_id"], card["sku"]) != (mid, sku)]
            raise ToolError("ეს შეთავაზება აღარ არის ხელმისაწვდომი.")
        s.recommendations.clear()
        s.quick_offer_keys.clear()
        s.selected_offer = (mid, sku)
        s.ui_note = (f"[UI] მომხმარებელმა განსახილველად მონიშნა merchant_id={mid}, sku={sku}. "
                     "ეს არც შეკვეთის, არც გადახდის თანხმობაა.")
        reply = OFFER_SELECTED if checkout_allowed(mid) else _COMPARE_OFFER_SELECTED
        s.messages.extend([{"role": "user", "content": "მინდა მონიშნული ვარიანტის განხილვა."},
                           {"role": "assistant", "content": reply}])
        return reply

    async def start_plugin_checkout(self, s: Session, sku: str) -> str:
        """Open a draft only after a user's explicit click in Agent Guard."""
        from common.plugin_handoff import plugin_sku

        if not plugin_sku(sku):
            raise ToolError("ნივთის ბმული არასწორია.")
        old = s.selected_offer
        s.selected_offer = ("store_main", sku)
        try:
            return await self.start_selected_checkout(s, "store_main", sku)
        except Exception:
            s.selected_offer = old
            raise

    async def start_selected_checkout(self, s: Session, mid: str, sku: str) -> str:
        """A deliberate UI purchase intent opens a draft, never a payment."""
        key = (mid, sku)
        visible = key == s.selected_offer or any(
            (offer["merchant_id"], offer["sku"]) == key for offer in s.recommendations)
        if (not self.checkout_forms or not visible or s.pending
                or s.intent_status in {"active", "awaiting_funds"}
                or not checkout_allowed(mid) or not self._trusted_recommendation_store(s, mid)):
            raise ToolError("ეს შეთავაზება ახლა შესაძენად მიუწვდომელია.")
        product = await self._get_product(s, mid, sku)
        if not self._catalog_candidate(s, mid, product):
            raise ToolError("ეს ნივთი აღარ არის ხელმისაწვდომი.")
        s.selected_offer = key
        if needs_account(mid) and mid not in s.store_accounts:
            self._store_connection(s, mid, sku)
            s.recommendations.clear()
            return PENDING_TEXT["store_connection"]
        self._checkout_details(s, mid, sku)
        return PENDING_TEXT["checkout_details"]

    async def select_quick_offer(self, s: Session, mid: str, sku: str) -> str:
        if self.checkout_forms and any(card["merchant_id"] == mid and card["sku"] == sku
                                       for card in s.recommendations):
            return await self.select_recommendation(s, mid, sku)
        if (mid, sku) not in s.quick_offer_keys:
            raise ToolError("ეს შეთავაზება მიმდინარე ძიებაში არ არის.")
        product = await self._get_product(s, mid, sku)
        if not self._catalog_candidate(s, mid, product):
            raise ToolError("ეს შეთავაზება აღარ არის ხელმისაწვდომი.")
        s.quick_offer_keys.clear()
        s.recommendations.clear()
        if mid not in s.store_accounts:
            self._store_connection(s, mid, sku)
            return PENDING_TEXT["store_connection"]
        s.ui_note = f"[UI] მომხმარებელმა აირჩია ნივთი (merchant_id={mid}, sku={sku})."
        return "ვარიანტი მონიშნულია. თუ გსურთ, შეკვეთის პირობები დავაზუსტოთ."

    def _store_connection(self, s: Session, mid: str, sku: str) -> dict:
        key = (mid, sku)
        product = s.products.get(key)
        if (mid not in self.merchants.ids or mid in s.removed_stores or not checkout_allowed(mid)
                or not needs_account(mid) or not self._catalog_candidate(s, mid, product)
                or s.inspected_details.get(key) != _detail_hash(product)):
            raise ToolError("დაკავშირებამდე გადაამოწმე მომხმარებლის მიერ არჩეული ზუსტი ნივთი.")
        if mid in s.store_accounts:
            return {"status": "already_connected"}
        if s.pending:
            raise ToolError("ჯერ დაასრულე მიმდინარე დასტური.")
        s.pending = {"kind": "store_connection", "merchant_id": mid, "sku": sku,
                     "title": str(product.get("title_ka") or sku)}
        s.quick_offer_keys.clear()
        return {"status": "pending_user"}

    def _checkout_details(self, s: Session, mid: str, sku: str, defaults: dict | None = None) -> dict:
        if not self.checkout_forms or s.pending or s.intent_status in {"awaiting_funds", "active"}:
            raise ToolError("შეკვეთის დეტალების ახალი ფორმა ახლა ვერ გაიხსნება.")
        key = (mid, sku)
        product = s.products.get(key)
        if (mid != "store_main" or mid not in self.allowed(s) or not checkout_allowed(mid)
                or not self._catalog_candidate(s, mid, product)
                or s.inspected_details.get(key) != _detail_hash(product)):
            raise ToolError("ფორმის გახსნამდე საჭიროა არჩეული ნივთის გადამოწმება და მაღაზიის ანგარიშის დაკავშირება.")
        title = str(product.get("title_ka") or sku)
        category = str(product.get("category") or "other")
        requires_size = _requires_size(category, title)
        defaults = defaults or {}
        budget = defaults.get("max_total_gel")
        if budget is None:
            # Unscoped limits from previous products must not carry over to this item.
            last_user = next((msg.get("content") for msg in reversed(s.messages)
                              if msg.get("role") == "user"), None)
            if (isinstance(last_user, str) and not last_user.startswith("[UI]")
                    and (title.casefold() in last_user.casefold() or sku.casefold() in last_user.casefold())
                    and re.search(r"ბიუჯეტ|მდე|მაქსიმუმ|ლარს\s+არ", last_user, re.I)):
                match = _BUDGET.search(last_user)
                if match:
                    budget = float(match[1].replace(",", "."))
        budget = budget if type(budget) in (int, float) and math.isfinite(budget) and 0 < budget <= 1000000 else None
        qty = defaults.get("quantity")
        s.pending = {
            "kind": "checkout_details", "form_id": uuid4().hex, "merchant_id": mid, "sku": sku,
            "title": title, "category": category, "quantity": qty if type(qty) is int and 1 <= qty <= 99 else 1,
            "max_total_gel": budget, "payment_methods": payment_methods(mid),
            "requires_size": requires_size,
            "requires_color": requires_size or category.casefold() in {"clothing", "apparel", "ტანსაცმელი"},
            "size": str(defaults.get("size") or "")[:60],
            "color_preference_ka": str(defaults.get("color_preference_ka") or "")[:80],
        }
        s.recommendations.clear()
        s.quick_offer_keys.clear()
        return {"status": "pending_user"}

    def checkout_method_options(self, s: Session) -> list[str]:
        intent = s.intent or {}
        constraints = intent.get("constraints") or {}
        if (not self.checkout_forms or s.intent_status not in {"pending_user", "active"}
                or not intent.get("ship_to") or s.payment or s.bundle
                or (s.pending or {}).get("kind") not in {None, "intent", "card", "budget_confirm", "solana_quote"}
                or constraints.get("allowed_merchants") != ["store_main"]
                or not (constraints.get("item_hints") or {}).get("product_sku")
                or "store_main" not in self.allowed(s)):
            return []
        return payment_methods("store_main")

    async def change_checkout_method(self, s: Session, method: str, intent_id: str) -> str:
        """Replace the signed method with a new draft, never approve or pay it."""
        old = s.require_intent()
        if old["id"] != intent_id or method not in self.checkout_method_options(s):
            raise ToolError("ამ შეკვეთაზე გადახდის მეთოდის შეცვლა ახლა ვერ მოხერხდება.")
        constraints = old["constraints"]
        if constraints.get("payment_method") == method:
            return "ეს გადახდის მეთოდი უკვე არჩეულია."
        # Keep address, SKU, size, quantity, and spending ceiling unchanged.
        draft = self.guard.propose_intent({
            "user_id": s.user_id, "ship_to": old["ship_to"], "trace_id": s.trace_id,
            "natural_language_ka": old["natural_language_ka"],
            "constraints": {**constraints, "payment_method": method},
            **({"hitl_policy": old["hitl_policy"]} if old.get("hitl_policy") else {}),
        })
        try:
            self.guard.revoke(old["id"])
        except Exception:
            self.guard.revoke(draft["id"], missing_ok=True)
            raise
        preview = (s.pending or {}).get("checkout_preview")
        s.intent = draft
        s.pending = {"kind": "intent", "intent": draft}
        if preview:
            s.pending["checkout_preview"] = preview
        s.card = None
        s.ui_note = None
        s.log("checkout_method_changed", previous_intent_id=old["id"], method=method)
        return f"ავირჩიე {PAYMENT_METHODS_KA[method]}. შეკვეთის დეტალები უცვლელია. გადაამოწმეთ და დაადასტურეთ."

    async def preview_checkout_details(self, s: Session, form_id: str, qty: int,
                                       city: str, method: str, size: str | None = None) -> dict:
        pending = s.pending or {}
        if (pending.get("kind") != "checkout_details" or not form_id or form_id != pending.get("form_id")
                or type(qty) is not int or not 1 <= qty <= 99 or not city.strip() or len(city) > 60):
            raise ToolError("შეკვეთის დეტალები ვერ დადასტურდა.")
        mid, sku = pending["merchant_id"], pending["sku"]
        if mid not in self.allowed(s) or not checkout_allowed(mid) or method not in payment_methods(mid):
            raise ToolError("ამ შეკვეთისთვის გადახდის მეთოდი ვერ დადასტურდა.")
        # Preview is read-only: don't place an order or approve a mandate here.
        account = s.store_accounts.get(mid)
        if needs_account(mid) and not account:
            raise ToolError("მაღაზიის ანგარიშის დაკავშირება საჭიროა.")
        item = {"sku": sku, "quantity": qty}
        if size:
            item["size"] = size
        try:
            preview = await self.merchants.call(mid, "create_quote",
                {"items": [item], "city": city, "account": account})
            lines, total = preview["items"], preview["total"]
            delivery = preview["shipping"]["amount"]
            if (preview["merchant_id"] != mid or len(lines) != 1 or lines[0]["sku"] != sku
                    or lines[0]["quantity"] != qty or total["currency"] != "GEL"
                    or delivery["currency"] != "GEL" or type(total["amount_minor"]) is not int
                    or type(delivery["amount_minor"]) is not int
                    or not 0 < total["amount_minor"] <= 100_000_000
                    or not 0 <= delivery["amount_minor"] <= total["amount_minor"]
                    or (preview.get("payment_methods") is not None and method not in preview["payment_methods"])):
                raise ValueError("unconfirmed checkout quote")
        except (ToolError, httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError, ExceptionGroup):
            raise ToolError("მაღაზიიდან შეკვეთის ჯამი ვერ დადასტურდა. გადახდა არ დაწყებულა.") from None
        return {"total": total, "shipping": delivery}

    async def submit_checkout_details(self, s: Session, details: dict) -> str:
        """Only the UI can submit these fields. Create a draft, not an order or payment."""
        pending = s.pending
        if not pending or pending.get("kind") != "checkout_details" or details.get("form_id") != pending.get("form_id"):
            raise ToolError("ეს ფორმა აღარ არის აქტიური.")
        addr_id, new = details.get("address_id"), details.get("new_address")
        if bool(addr_id) == bool(new):
            raise ToolError("აირჩიეთ შენახული მისამართი ან შეავსეთ ახალი.")
        addr = next((a for a in s.saved_addresses if a["address_id"] == addr_id), None) if addr_id else new
        if not isinstance(addr, dict):
            raise ToolError("არჩეული მისამართი აღარ არის ხელმისაწვდომი.")
        address = {k: " ".join(str(addr.get(k) or "").split()) for k in (*ADDRESS_FIELDS, "note_ka")}
        try:
            ShipTo.model_validate(address)
            if not 9 <= sum(c.isdigit() for c in address["phone"]) <= 15:
                raise ValueError("invalid phone digits")
        except (ValidationError, ValueError):
            raise ToolError("შეამოწმეთ მიმღები, ტელეფონი, ქალაქი და მისამართი.") from None
        qty, method = details.get("quantity"), details.get("payment_method")
        if type(qty) is not int or not 1 <= qty <= 99:
            raise ToolError("მიუთითეთ რაოდენობა 1-დან 99-მდე.")
        if method not in payment_methods(pending["merchant_id"]):
            raise ToolError("აირჩიეთ მაღაზიის მიერ მხარდაჭერილი გადახდის გზა.")
        size = str(details.get("size") or "").strip()[:60]
        color = str(details.get("color_preference_ka") or "").strip()[:80]
        if (pending["requires_size"] and not size) or (pending["requires_color"] and not color):
            raise ToolError("მიუთითეთ ნივთის ზომა და ფერის არჩევანი.")
        mid, sku = pending["merchant_id"], pending["sku"]
        product = await self._get_product(s, mid, sku)
        if not self._catalog_candidate(s, mid, product):
            raise ToolError("არჩეული ნივთი აღარ არის ხელმისაწვდომი.")
        preview = await self.preview_checkout_details(s, pending["form_id"], qty, address["city"], method, size)
        if details.get("shown_quote") is not None and details["shown_quote"] != preview:
            raise ToolError("ჯამი განახლდა. გადაამოწმეთ ახალი თანხა ფორმაში; გადახდა არ დაწყებულა.")
        total, delivery = preview["total"], preview["shipping"]
        limit = total["amount_minor"] / 100
        explicit_limit = pending.get("max_total_gel")
        if type(explicit_limit) in (int, float) and math.isfinite(explicit_limit) and 0 < explicit_limit < limit:
            limit = explicit_limit
        previous_address = s.chosen_address
        s.chosen_address = address
        try:
            self._propose_intent(s, {
                "natural_language_ka": f"მონიშნული ნივთი: {pending['title']} · {qty} ცალი",
                "category": str(product.get("category") or pending["category"]),
                "query_ka": pending["title"], "product_sku": sku, "max_items": qty,
                "max_total_gel": limit, "payment_method": method, "use_saved_address": True,
                "size": size, "color_preference_ka": color,
            }, confirmed_color=color or None, confirmed_quantity=qty)
        except Exception:
            s.chosen_address = previous_address
            raise
        s.remember_delivery = bool(details.get("remember", True))
        if s.pending and s.pending.get("kind") == "intent":
            s.pending["checkout_preview"] = {"total": total, "shipping": delivery}
        return "მაღაზიამ ჯამი დათვალა. გადაამოწმეთ ქვემოთ და დაადასტურეთ."

    async def cancel_checkout_details(self, s: Session) -> str:
        if s.pending and s.pending.get("kind") == "checkout_details":
            s.pending = None
        return "ფორმა დავხურე. შეკვეთა არ გაფორმებულა."

    async def finish_service_order(self, s: Session, summary: str | None) -> str:
        """UI: „ჩქარას“ / Crypto Shop-ის შეკვეთის ბარათი დადასტურდა (summary) ან გაუქმდა (None)."""
        return service_tools.finish(s, summary)

    async def finish_store_connection(self, s: Session, approved: bool) -> str:
        pending = s.pending
        if not pending or pending["kind"] != "store_connection":
            raise ToolError("დაკავშირების მოთხოვნა აღარ არის აქტიური.")
        mid, sku = pending["merchant_id"], pending["sku"]
        if approved and mid not in s.store_accounts:
            raise ToolError("მაღაზიის ანგარიში ჯერ არ დაკავშირებულა.")
        s.pending = None
        if not approved:
            return "კარგი, შეკვეთას არ ვაგრძელებ. თუ გსურთ, სხვა ვარიანტსაც მოვძებნი."
        product = await self._get_product(s, mid, sku)
        if not self._catalog_candidate(s, mid, product):
            return "ანგარიში დაკავშირებულია, მაგრამ შერჩეული ნივთი აღარ არის ხელმისაწვდომი."
        if self.checkout_forms:
            defaults = {"quantity": pending["demo_quantity"]} if "demo_quantity" in pending else None
            self._checkout_details(s, mid, sku, defaults)
            return PENDING_TEXT["checkout_details"]
        s.ui_note = (f"[UI] მომხმარებელმა აირჩია ნივთი (merchant_id={mid}, sku={sku}) და მაღაზიის ანგარიში დააკავშირა. "
                     "ჯერ მხოლოდ საჭირო შეკვეთის დეტალები ჰკითხე; არაფერი შეუკვეთო დასტურამდე.")
        return await self.send(s, "გავაგრძელოთ ამ ნივთით.")

    async def approve_intent(self, s: Session, approve: bool) -> str:
        """UI: მომხმარებელმა Intent-ის ბარათზე „ვადასტურებ" ან „არა" დააჭირა."""
        assert s.pending and s.pending["kind"] == "intent"
        s.pending = None
        bundle, s.bundle = s.bundle, None
        if not approve:
            s.log("intent_rejected")
            if bundle:  # ნაკრების მიზანი არ დადასტურდა: ძველი მიზანი ისევ მოქმედებს
                self.guard.revoke(s.require_intent()["id"])
                s.intent = self.guard.get_mandate(bundle["previous_intent"])
                return await self.send(s, "[UI] მომხმარებელმა ნაკრების მიზანი არ დაადასტურა. გააგრძელე ძველი მიზნით, "
                                          "მხოლოდ თავდაპირველი ნივთით.")
            return await self.send(s, "[UI] მომხმარებელმა მიზანი არ დაადასტურა.")
        s.intent = self.guard.approve_intent(s.require_intent()["id"])
        details = {}
        if (self.checkout_forms and jury_mode() and os.getenv("TBC_MODE") == "mock"
                and s.intent.get("constraints", {}).get("payment_method") == "card_prepaid"):
            lookup = getattr(self.user_data, "default_demo_card_last4", None)
            if callable(lookup):
                details["demo_last4"] = lookup(s.user_id)
        s.log("intent_approved", intent_id=s.intent["id"], **details)
        hint = " გააგრძელე ძებნა."
        constraints = s.intent.get("constraints") or {}
        selected = constraints.get("item_hints") or {}
        if constraints.get("payment_method") == "solana_devnet":
            return await self._prepare_devnet_quote(s, selected)
        if selected.get("requested_quantity") and selected.get("product_sku"):
            hint = (f" ფორმით არჩევანი დადასტურდა: merchant_id=store_main, sku={selected['product_sku']}, "
                    f"quantity={selected['requested_quantity']}, size={selected.get('size') or 'უცვლელი'}, "
                    f"payment_method={constraints.get('payment_method')}. "
                    "აღარ ჰკითხო მიწოდების მონაცემები; გამოიყენე create_quote ზუსტად ამ არჩევანით. "
                    "გადახდისა და შეკვეთის არსებული დასტურები არ გამოტოვო.")
        if bundle:  # ახალი მიზანი დადასტურდა: ძველს ვაუქმებთ (hold თავისუფლდება)
            self.guard.revoke(bundle["previous_intent"])
            self.guard.release_hold(bundle["previous_intent"])  # ძველი მიზნის დაბლოკილი თანხა თავისუფლდება
            s.log("intent_replaced", old=bundle["previous_intent"], new=s.intent["id"])
            hint = f' გააგრძელე ნაკრების შეთავაზებით: request_cart_mandate(quote_id="{bundle["quote_id"]}").'
        if s.intent_status == "awaiting_funds":  # PREAUTH_MODE=intent: hold მაქსიმალურ თანხაზე
            hold = self.guard.create_hold(s.intent["id"])
            s.log("hold", hold=hold)
            s.intent = self.guard.get_mandate(s.intent["id"])
            if s.intent_status == "funding_failed":
                return await self.send(s, "[UI] ბანკმა ბარათზე თანხის დაბლოკვა უარყო "
                                          f"({(hold.get('decline') or {}).get('code')}). აუხსენი მომხმარებელს.")
            if s.intent_status != "active":
                s.pending = {"kind": "funding", "hold": hold, "hint": hint}
                return "ბარათის დასადასტურებლად გადადით ბანკის გვერდზე. დადასტურების შემდეგ გავაგრძელებ."
        return await self.send(s, f"[UI] მომხმარებელმა მიზანი დაადასტურა ({s.intent['id']}).{hint}")

    async def funding_done(self, s: Session, _: bool = True) -> str:
        """UI: მომხმარებელი ბანკის გვერდიდან დაბრუნდა. ვამოწმებთ, hold დადასტურდა თუ არა."""
        assert s.pending and s.pending["kind"] == "funding"
        try:  # bank callback შეიძლება არ მოვიდეს: adapter-ს ვთხოვთ, ბანკს თვითონ ჰკითხოს სტატუსი
            self.guard.hold_status(s.require_intent()["id"])
        except Exception:  # noqa: BLE001 — Mandate-ის სტატუსი მაინც ქვემოთ მოწმდება
            pass
        s.intent = self.guard.get_mandate(s.require_intent()["id"])
        if s.intent_status == "active":
            hint = s.pending.get("hint") or " გააგრძელე ძებნა."
            s.pending = None
            return await self.send(s, "[UI] ბარათი დადასტურდა, თანხა დაბლოკილია." + hint)
        if s.intent_status == "awaiting_funds":
            return "ბანკს ჯერ არ დაუდასტურებია. სცადეთ ცოტა ხანში."
        s.pending = None
        return await self.send(s, f"[UI] ბარათი ვერ დადასტურდა (სტატუსი: {s.intent_status}). აუხსენი მომხმარებელს.")

    def _close_devnet_intent(self, s: Session) -> None:
        self.guard.revoke(s.require_intent()["id"])
        s.intent = None

    async def _prepare_devnet_quote(self, s: Session, hints: dict) -> str:
        if not solana_store_demo_enabled() or s.intent_status != "active":
            return "საცდელი Solana გადახდა ახლა მიუწვდომელია."
        try:
            quote = await self._create_quote(s, {"merchant_id": "store_main", "sku": hints["product_sku"],
                                                "quantity": int(hints["requested_quantity"]), "size": hints.get("size")})
            total = quote["total"]["amount_minor"]
            limit = s.require_intent()["constraints"]["max_total"]["amount_minor"]
            if total > limit:
                self._close_devnet_intent(s)
                return (f"მიტანის ჩათვლით ჯამი {total / 100:g} ₾-ია, თქვენი ლიმიტი კი {limit / 100:g} ₾. "
                        "გადახდა არ გაგზავნილა.")
            signed = self._request_cart(s, quote["quote_id"])
            if signed.get("status") != "signed":
                self._close_devnet_intent(s)
                return "შეკვეთის პირობები ვერ დადასტურდა. გადახდა არ გაგზავნილა."
            cart = s.carts[signed["cart_id"]]
            if cart["total"] != quote["total"]:
                self._close_devnet_intent(s)
                return "შეკვეთის ჯამი შეიცვალა. გადაამოწმეთ პირობები; გადახდა არ გაგზავნილა."
        except ToolError as exc:
            if s.intent:
                self._close_devnet_intent(s)
            # Never echo merchant payloads or internal tool diagnostics into the chat.
            error = str(exc)
            if "ზომა" in error:
                return "მაღაზიამ არჩეული ზომა ვერ დაადასტურა. აირჩიეთ ხელმისაწვდომი ზომა; თანხა არ გადარიცხულა."
            if "შეიცვალა" in error or "აღარ დასტურდება" in error:
                return "ნივთის მონაცემები შეიცვალა ან ნივთი აღარ არის ხელმისაწვდომი. თავიდან შეამოწმეთ არჩევანი; თანხა არ გადარიცხულა."
            return "ამ ნივთის ფასი ან ხელმისაწვდომობა ვერ დადასტურდა. თანხა არ გადარიცხულა."
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            if s.intent:
                self._close_devnet_intent(s)
            return "შეკვეთის პირობები ვერ გადავამოწმე. გადახდა არ გაგზავნილა."
        s.pending = {"kind": "solana_quote", "quote_id": quote["quote_id"], "cart_id": signed["cart_id"],
                     "intent_id": s.intent["id"], "total": total, "shipping": quote["shipping"]["amount"],
                     "sku": hints["product_sku"], "quantity": int(hints["requested_quantity"]),
                     "title": s.products[("store_main", hints["product_sku"])].get("title_ka", hints["product_sku"])}
        return f"შეკვეთის ჯამი მიტანის ჩათვლით {total / 100:g} ₾-ია. გადავიხადო საცდელი Solana-თი?"

    def linked_devnet_wallet(self, s: Session) -> str | None:
        if not personal_devnet_wallet_required():
            return None
        lookup = getattr(self.user_data, "devnet_wallet", None)
        value = lookup(s.user_id) if callable(lookup) else None
        return value if isinstance(value, str) else None

    async def confirm_devnet_quote(self, s: Session, approve: bool, quote_id: str) -> str:
        pending = s.pending or {}
        if (not solana_store_demo_enabled() or pending.get("kind") != "solana_quote"
                or quote_id != pending.get("quote_id") or s.intent_status != "active"
                or (s.intent or {}).get("id") != pending.get("intent_id")):
            raise ToolError("ეს შეთავაზება აღარ არის აქტიური. მოითხოვეთ ახალი ფასი.")
        cid = pending["cart_id"]
        cart = s.carts.get(cid) or {}
        if ((cart.get("total") or {}).get("amount_minor") != pending["total"]
                or cart.get("intent_id") != pending["intent_id"]
                or (cart.get("quote") or {}).get("quote_id") != quote_id):
            raise ToolError("კალათა ნაჩვენებ შეკვეთას არ ემთხვევა.")
        if approve and personal_devnet_wallet_required() and not (self.linked_devnet_wallet(s) or ready_demo_payer()):
            return "ჯერ მიაბით საკუთარი Devnet საფულე გადახდის მეთოდებში."
        s.pending = None  # one consent can attempt at most one payment
        if not approve:
            self._close_devnet_intent(s)
            return "ამ შეკვეთას აღარ გავაგრძელებ. გადახდა არ გაგზავნილა."
        result = self._request_payment(s, cid, devnet_confirmed=True)
        s.log("devnet_payment_result", status=result["status"], decline=result.get("decline"),
              payment_id=result.get("payment_id"))
        return self._devnet_payment_reply(s, result)

    def _devnet_payment_reply(self, s: Session, result: dict) -> str:
        status = result.get("status")
        if status == "captured":
            return f"მაღაზიამ Devnet გადახდა დაადასტურა. შეკვეთა {result.get('order_id')}."
        if status == "pending_devnet_verification":
            if (s.pending or {}).get("kind") == "solana_wallet_proof":
                return "გადაიხადეთ საკუთარი საფულიდან Devnet-ზე და ჩასვით ტრანზაქციის ხელმოწერა ქვემოთ."
            return PENDING_TEXT["solana_verify"]
        if status == "requires_human":
            return "გადახდას უსაფრთხოების დამატებითი დასტური სჭირდება."
        decline = result.get("decline") or {}
        if decline.get("code") == "DEVNET_INSUFFICIENT_FUNDS":
            self._close_devnet_intent(s)
            return decline["message_ka"]
        if status in {"blocked", "declined", "rejected_by_human"}:
            self._close_devnet_intent(s)
            return {
                "STORE_LOGIN_EXPIRED": "მაღაზიის სესია ამოიწურა. ხელახლა დააკავშირეთ ანგარიში; თანხა არ გადარიცხულა.",
                "STORE_REJECTED": "მაღაზიამ შეკვეთა ვერ მიიღო. გადაამოწმეთ ნივთის მარაგი და მიტანის დეტალები; თანხა არ გადარიცხულა.",
                "STORE_UNAVAILABLE": "მაღაზია დროებით მიუწვდომელია. თანხა არ გადარიცხულა.",
                "DEVNET_TERMS_MISMATCH": "მაღაზიის თანხა ან მიმღები დადასტურებულ პირობებს არ ემთხვევა. თანხა არ გადარიცხულა.",
                "DEVNET_FEE_UNKNOWN": "Devnet-ის საკომისიო ვერ შემოწმდა. თანხა არ გადარიცხულა.",
                "DEVNET_PAYER_MISSING": "საცდელი Solana საფულე ამ დემოში მიუწვდომელია. თანხა არ გადარიცხულა.",
            }.get(decline.get("code"), "საცდელი გადახდა არ შესრულდა.")
        return "გადახდა ჯერ ვერ დადასტურდა. ავტომატურად აღარ გავიმეორებ."

    async def submit_wallet_proof(self, s: Session, signature: str) -> str:
        payment = (s.pending or {}).get("payment") or {}
        if (s.pending or {}).get("kind") != "solana_wallet_proof":
            raise ToolError("ეს შეკვეთა ხელმოწერას აღარ ელოდება.")
        result = self.guard.submit_devnet_proof(payment["payment_id"], signature)
        if (result.get("payment_id") != payment["payment_id"] or result.get("cart_id") != payment["cart_id"]
                or result.get("status") != "captured"):
            raise ToolError("მაღაზიამ ამ შეკვეთის გადახდა ჯერ ვერ დაადასტურა.")
        s.payment, s.pending = result, None
        self._refresh_intent(s)
        return f"მაღაზიამ გადახდა დაადასტურა. შეკვეთა {result['order_id']}."

    async def verify_devnet_payment(self, s: Session) -> str:
        pending = s.pending or {}
        if pending.get("kind") != "solana_verify":
            raise ToolError("მიმდინარე Devnet გადახდა არ არის.")
        before = pending["payment"]
        result = self.guard.payment_status(before["payment_id"])
        if result.get("payment_id") != before["payment_id"] or result.get("cart_id") != before["cart_id"]:
            raise ToolError("მაღაზიის პასუხი ამ კალათას არ ემთხვევა.")
        if result.get("status") == "captured":
            s.payment, s.pending = result, None
            self._refresh_intent(s)
            return f"მაღაზიამ Devnet გადახდა დაადასტურა. შეკვეთა {result['order_id']}."
        return PENDING_TEXT["solana_verify"]

    async def decide_payment(self, s: Session, approve: bool) -> str:
        """UI: Firewall-ის ask_human ბარათზე მომხმარებლის პასუხი → ახალი decision → adapter resume."""
        assert s.pending and s.pending["kind"] == "payment"
        p, s.pending = s.pending["payment"], None
        decision = self.guard.human_choice(p["decision"]["decision_id"], "approve" if approve else "reject")
        s.log("payment_human", decision_id=decision["decision_id"], approve=approve)
        s.payment = self.guard.resume_payment(p["payment_id"], decision["decision_id"])
        if s.require_intent()["constraints"].get("payment_method") == "solana_devnet":
            result = s.payment
            if result["status"] not in ORDER_DONE:
                s.payment = None
            self._set_devnet_pending(s, result)
            self._refresh_intent(s)
            return self._devnet_payment_reply(s, result)
        if self._set_devnet_pending(s, s.payment):
            s.payment = None
            return PENDING_TEXT["solana_verify"]
        self._refresh_intent(s)
        if s.payment["status"] == "rejected_by_human":
            return await self.send(s, "[UI] მომხმარებელმა გადახდა უარყო. შესთავაზე სხვა ვარიანტი ან დაასრულე.")
        return await self.send(s, f"[UI] მომხმარებელმა გადახდა დაადასტურა. შედეგი: "
                                  f"{json.dumps(s.payment, ensure_ascii=False)}")

    async def decide_store(self, s: Session, approve: bool) -> str:
        """UI: აგენტის შეთავაზებულ მაღაზიაზე მომხმარებლის პასუხი. სანდოების სიას UI ბაზაში ინახავს."""
        assert s.pending and s.pending["kind"] == "store"
        mid, s.pending = s.pending["merchant_id"], None
        name = merchant_name(mid)
        if approve and not checkout_allowed(mid):
            return JURY_CHECKOUT_MESSAGE
        if approve:
            if s.trusted is not None and mid not in s.trusted:
                s.trusted.append(mid)
            s.log("store_added", merchant_id=mid)
            return await self.send(s, f"[UI] მომხმარებელმა „{name}“ სანდო მაღაზიებში დაამატა. "
                                      "ის ძებნაშიც გამოიყენე.")
        s.log("store_declined", merchant_id=mid)
        return await self.send(s, f"[UI] მომხმარებელმა „{name}“ არ დაამატა. გააგრძელე მხოლოდ მის სანდო მაღაზიებში.")

    async def decide_bundle(self, s: Session, approve: bool) -> str:
        """UI: აქციის ნაკრებზე მომხმარებლის პასუხი. თანხმობისას ახალი მიზანი (მეტი ნივთი, ახალი ბიუჯეტი), რომელსაც
        მომხმარებელი ბარათზე ადასტურებს; ძველი მიზანი უქმდება მხოლოდ ახლის დასტურის შემდეგ (approve_intent)."""
        assert s.pending and s.pending["kind"] == "bundle"
        p, s.pending = s.pending, None
        if not approve:
            s.log("bundle_declined", promo_id=p["promo_id"])
            return await self.send(s, "[UI] მომხმარებელმა ნაკრებზე უარი თქვა. გააგრძელე მხოლოდ თავდაპირველი ნივთით "
                                      f"(quote_id=\"{p['single_quote_id']}\"); მეორე ნივთს არ დაამატო.")
        old = s.require_intent()
        if self._fits(old, p["quote"]):  # ნაკრები ძველ მიზანშიც ეტევა: ახალი მიზანი არ სჭირდება
            s.log("bundle_accepted", promo_id=p["promo_id"], new_intent=False)
            return await self.send(s, "[UI] მომხმარებელი ნაკრებს დაეთანხმა. გააგრძელე: "
                                      f"request_cart_mandate(quote_id=\"{p['quote_id']}\").")
        q = p["quote"]
        c = dict(old["constraints"])
        qty = sum(i["quantity"] for i in q["items"])
        c["max_items"] = max(c.get("max_items", 1), qty)
        c["categories"] = list(dict.fromkeys(c["categories"] + [i["category"] for i in q["items"]]))
        total = q["total"]["amount_minor"]
        c["max_total"] = {**c["max_total"], "amount_minor": max(c["max_total"]["amount_minor"], -(-total // 100) * 100)}
        c["item_hints"] = {**c.get("item_hints", {}), "query_ka": p["title_ka"]}
        c = {k: v for k, v in c.items() if v is not None}
        body = {"natural_language_ka": f"{old['natural_language_ka']} (+ ნაკრები: {p['title_ka']})",
                "constraints": c, "ship_to": old["ship_to"], "hitl_policy": old.get("hitl_policy") or {},
                "user_id": s.user_id, "trace_id": old["trace_id"]}
        new = self.guard.propose_intent(body)
        s.bundle = {"quote_id": p["quote_id"], "previous_intent": old["id"]}
        s.intent = new
        s.pending = {"kind": "intent", "intent": new}
        s.log("bundle_accepted", promo_id=p["promo_id"], new_intent=True)
        return ("ნაკრებისთვის მიზანი განვაახლე: რაოდენობა და ბიუჯეტი გაიზარდა. გადაამოწმეთ ბარათზე და დაადასტურეთ. "
                "სანამ არ დაადასტურებთ, ძველი მიზანი მოქმედებს.")

    @staticmethod
    def _fits(intent: dict, quote: dict) -> bool:
        c = intent["constraints"]
        return (sum(i["quantity"] for i in quote["items"]) <= c.get("max_items", 1)
                and {i["category"] for i in quote["items"]} <= set(c["categories"])
                and quote["total"]["amount_minor"] <= c["max_total"]["amount_minor"])

    async def choose_address(self, s: Session, address_id: str | None) -> str:
        """UI: შენახული მისამართის ბარათზე პასუხი. None: სხვა მისამართი სურს."""
        assert s.pending and s.pending["kind"] == "address"
        options, s.pending = s.pending["options"], None
        chosen = next((a for a in options if a["address_id"] == address_id), None)
        if chosen is None:
            s.chosen_address = None
            s.log("address_new")
            return await self.send(s, "[UI] მომხმარებელს სხვა მისამართი სურს. ჰკითხე მიმღები, ტელეფონი, ქალაქი და "
                                      "მისამართი.")
        s.chosen_address = {k: v for k, v in chosen.items() if k != "address_id"}
        s.log("address_reused", ship_to=s.chosen_address)
        return await self.send(s, "[UI] მომხმარებელმა აირჩია შენახული მისამართი: " + _address_line(s.chosen_address)
                                  + ". გამოიძახე propose_intent use_saved_address=true-ით, მისამართის ველების გარეშე.")

    async def change_address(self, s: Session, ship_to: dict) -> str:
        """UI: მომხმარებელმა დადასტურებული მიზნის მისამართი შეცვალა (გადახდამდე). ძველი მიზანი და მისი
        კალათები უქმდება, ბარათზე დაბლოკილი თანხა თავისუფლდება, ახალი მიზანი ახალი მისამართით დასტურს ელოდება."""
        old = s.require_intent()
        if s.payment and s.payment.get("status") in ORDER_DONE:
            raise ToolError("გადახდის შემდეგ მისამართი აღარ იცვლება.")
        if s.pending and s.pending["kind"] not in CHANGE_ADDRESS_DURING:
            raise ToolError("ჯერ უპასუხეთ ღია შეკითხვას.")
        if s.pending and s.pending["kind"] == "payment":  # გადახდის დასტურის ნაცვლად: კალათა ქვემოთ უქმდება
            s.log("payment_abandoned", payment_id=s.pending["payment"].get("payment_id"))
        s.pending = None
        for cart_id in s.carts:
            self.guard.revoke(cart_id, missing_ok=True)
        self.guard.revoke(old["id"], missing_ok=True)
        self.guard.release_hold(old["id"])
        previous = (s.bundle or {}).get("previous_intent")
        if previous and previous != old["id"]:  # ნაკრების მიზანი დასტურს ელოდა: ძველი (აქტიური) მიზანიც უქმდება
            self.guard.revoke(previous, missing_ok=True)
            self.guard.release_hold(previous)
        s.log("address_changed", old_intent_id=old["id"], ship_to=ship_to)
        s.quotes, s.carts, s.payment, s.bundle = {}, {}, None, None
        body = {"natural_language_ka": old["natural_language_ka"], "constraints": old["constraints"],
                "hitl_policy": old.get("hitl_policy"), "ship_to": ship_to, "user_id": s.user_id,
                "trace_id": s.trace_id}
        s.intent = self.guard.propose_intent({k: v for k, v in body.items() if v is not None})
        s.pending = {"kind": "intent", "intent": s.intent}
        s.ui_note = (f"[UI] მომხმარებელმა მისამართი შეცვალა: {_address_line(ship_to)}. ძველი მიზანი და კალათები "
                     "გაუქმდა; ახალი მიზანი დასტურს ელოდება. მიწოდების ფასი ქალაქზეა დამოკიდებული: შეთავაზება თავიდან აიღე.")
        return "მისამართი შევცვალე. გადაამოწმეთ ახალი მიზანი ბარათზე და დაადასტურეთ, მერე გავაგრძელებ."

    def allowed(self, s: Session) -> list[str]:
        """მიზანში ჩასაწერი მაღაზიები: სანდოები, რომლებთანაც აგენტს კავშირი აქვს (რიგი: აგენტის სიით).
        ანგარიშიან მაღაზიაში მხოლოდ მაშინ, თუ მომხმარებელს ანგარიში დაკავშირებული აქვს."""
        ids = self.merchants.ids if jury_mode() or s.trusted is None else [m for m in self.merchants.ids if m in s.trusted]
        return [m for m in ids if m not in s.removed_stores and checkout_allowed(m)
                and (not needs_account(m) or m in s.store_accounts)]

    def needs_login(self, s: Session) -> list[str]:
        """სანდო მაღაზიები, რომლებშიც ყიდვას ანგარიშის დაკავშირება აკლია."""
        ids = self.merchants.ids if jury_mode() or s.trusted is None else [m for m in self.merchants.ids if m in s.trusted]
        return [m for m in ids if m not in s.removed_stores and checkout_allowed(m)
                and needs_account(m) and m not in s.store_accounts]

    async def provide_card(self, s: Session, card: dict | None) -> str:
        """UI: მომხმარებელმა ბარათი შეიყვანა (None: უარი). მონაცემები LLM-ს არ გადაეცემა, მხოლოდ ბოლო 4 ციფრი."""
        assert s.pending and s.pending["kind"] == "card"
        approved_budget = s.pending.get("approved_budget")
        cart_id, s.pending = s.pending["cart_id"], None
        if approved_budget:
            if card is None:
                return "გადახდა გაუქმდა. შეკვეთა არ გაფორმებულა."
            s.card = card
            return self._finish_approved_budget_payment(s, cart_id)
        if card is None:
            s.log("card_declined_by_user")
            return await self.send(s, "[UI] მომხმარებელმა ბარათის შეყვანაზე უარი თქვა. გადახდა არ მოხდა.")
        s.card = card
        digits = "".join(ch for ch in str(card.get("number", "")) if ch.isdigit())
        s.log("card_added", last4=digits[-4:])
        return await self.send(s, f"[UI] მომხმარებელმა ბარათი შეიყვანა (…{digits[-4:]}). "
                                  f"გაიმეორე request_payment(cart_id=\"{cart_id}\").")

    # ---------- ციკლი ----------

    async def _run(self, s: Session) -> str:
        # A new user turn may resume old history with a different prompt or tool schema.
        # Within this turn, echo fresh response blocks unchanged during tool continuation.
        s.messages[:] = without_thinking(s.messages)
        s.recommendations.clear()
        text = ""
        searches: dict[tuple[str, str, str], set[str]] = {}
        last_search: dict[str, dict] = {}
        search_outcomes: dict[tuple[str, str, str], dict[str, tuple[str, ...] | None]] = {}
        last_key: tuple[str, str, str] | None = None
        inspected_products: list[tuple[str, str]] = []
        trouser_scope = _turn_trouser_scope(s.messages)

        async def finish(reply: str) -> str:
            original_reply = reply
            reply = _customer_reply(reply) if jury_mode() else reply
            outcomes = search_outcomes.get(last_key, {}) if last_key is not None else {}
            if reply_reports_no_matches(reply):
                return reply
            found = (any(self._catalog_candidate(s, mid, s.products.get((mid, sku)))
                         for mid, sku in inspected_products)
                     or any((mid, sku) not in s.blocked for by_store in search_outcomes.values()
                            for mid, skus in by_store.items() for sku in (skus or ())))
            if outcomes and not found:
                eligible = set(self.merchants.ids) - s.removed_stores
                complete = jury_mode() and eligible <= outcomes.keys()
                if complete or not reply.strip():
                    checked = any(skus is not None for skus in outcomes.values())
                    result = ("თქვენი მოთხოვნის შესაბამისი ვარიანტი ვერ ვიპოვე."
                              if checked else "ძიება ამჯერად ვერ დავასრულე. შეგიძლიათ ცოტა ხანში ისევ სცადოთ.")
                    if checked and (None in outcomes.values() or not complete):
                        result += " ძიება სრულად ვერ დავასრულე."
                    return result
            if reply.strip() and (search_outcomes or inspected_products):
                pairs = list(inspected_products)
                pairs.extend((mid, sku) for mid, skus in outcomes.items() for sku in skus or ())
                # A different query belongs on this card list only when named in the final reply.
                def mentioned(key: tuple[str, str]) -> bool:
                    title = str((s.products.get(key) or {}).get("title_ka") or "").casefold()
                    return bool(title and title in reply.casefold())
                for search_key, by_store in search_outcomes.items():
                    if search_key != last_key:
                        pairs.extend((mid, sku) for mid, skus in by_store.items() for sku in skus or ()
                                     if mentioned((mid, sku)))
                pairs = [key for key in pairs if _matches_trouser_scope(s.products.get(key) or {}, trouser_scope)]
                pairs.sort(key=lambda key: (not mentioned(key), key[0] != "store_main"))
                await self._set_recommendations(s, pairs)
            if original_reply.strip() and not reply.strip():
                return "თუ გსურთ, სხვა შესაფერის ვარიანტს მოვძებნი."
            if outcomes and not reply.strip():
                return "ძიებაში გამოჩნდა ვარიანტები, მაგრამ მათი შეჯამება ვერ მოვამზადე. გთხოვთ, ძიება გაიმეოროთ."
            return reply.strip() or "ამჯერად პასუხი ვერ მოვამზადე. გთხოვთ, სცადოთ ხელახლა."

        prompt = system_prompt(self.today())
        if self.checkout_forms:
            prompt += "\n" + service_tools.PROMPT_KA + "\n"
        if jury_mode():
            prompt += ("\nშიდა შეკვეთის წესი: checkout მხოლოდ checkout_allowed კატალოგისთვისაა. წესი მომხმარებელს არ გაუმეორო. "
                         "მხოლოდ ფასების შედარებისთვის შეგიძლია search_products და get_product მიზნის დადასტურებამდეც; "
                         "საყიდლად ჯერ მოძებნე და get_product-ით წაიკითხე ზუსტი პროდუქტი; "
                         "მომხმარებლის არჩევანს დაელოდე, შემდეგ დააზუსტე საქონლის ნაკლული დეტალები და მხოლოდ მერე propose_intent-ში ჩაწერე "
                         "product_sku და verified_details_ka. "
                         "„ყველაფრის“ კონკრეტული ნივთის რეკომენდაციამდე გამოიძახე search_products ან get_product; "
                         "„ჩქარა“ და Crypto Shop თავიანთ საძიებო ხელსაწყოებს იყენებენ. "
                         "„ყველაფრის“ შეთავაზებებს ჩატი ავტომატურად აჩვენებს ფოტოებით, როცა ფოტო არსებობს. "
                         "ნუ მოითხოვ მისამართს შედარებისთვის. შეადარე მხოლოდ ინტეგრირებული კატალოგები. "
                         "ჩვეულებრივი შედარების კატალოგის შედეგს შეკვეთად ნუ წარმოაჩენ. „ჩქარას“ და Crypto Shop-ის დასტურის ბარათი ცალკე პროცესია.")
        if self.checkout_forms:
            prompt += ("\n„ყველაფერში“ მომხმარებლის მიერ არჩეული და გადამოწმებული ნივთით შეკვეთის გაგრძელებისას "
                       "request_checkout_details-ის ფორმა გახსენი. რაოდენობა, ბიუჯეტი, მისამართი, "
                       "ტელეფონი და გადახდის გზა თავისუფალ ჩატში არ ჩამოათვლევინო. "
                       "ფორმის გაგზავნა ჯერ მანდატის შექმნაა, არა გადახდა.")
        if self.merchants.ids == ["store_main"]:
            prompt += ("\nსაცალო ნივთების კატალოგი მხოლოდ „ყველაფერია“. საცალო კატალოგის ძებნას სხვა მაღაზიაში ნუ დაჰპირდები. "
                       "ეს არ ზღუდავს „ჩქარას“ მენიუსა და Crypto Shop-ის ფასების ცალკე ხელსაწყოებს. "
                       "თუ ნივთი ვერ იპოვე, მოკლედ უთხარი, რომ „ყველაფრის“ კატალოგში ვერ იპოვე.")
        user_turns = [m for m in s.messages if m.get("role") == "user" and isinstance(m.get("content"), str)]
        if (len(user_turns) == 2 and any(m.get("role") == "assistant" and m.get("content") == THERMOS_QUESTION
                                         for m in s.messages)):
            prompt += ("\nახლა თერმოსის მოცულობისა და ბიუჯეტის დაზუსტებას უპასუხეს. სანამ მისამართს, ანგარიშს ან "
                       "გადახდას ახსენებ, სანდო კატალოგებში წაიკითხე შეთავაზებები, აჩვენე შესაბამისი "
                       "ნივთები და დაელოდე არჩევანს. უცნობი მოცულობა ან თბოიზოლაციის დრო არ გამოიგონო.")
        if s.selected_offer:
            prompt += ("\nმონიშნული ნივთი განსახილველადაა, არა საყიდლად. შეკვეთა მხოლოდ მკაფიო თხოვნით მოამზადე. "
                       "უპასუხე მხოლოდ მიმდინარე შეკითხვას. უკვე ნაჩვენებ ნივთს ხელახლა ნუ შესთავაზებ "
                       "და უკვე გაცემულ პასუხს ან დაზუსტების კითხვას ნუ გაიმეორებ.")
        for _ in range(MAX_STEPS):
            resp = self.llm(prompt, s.messages, self.tools)
            if resp.stop_reason == "refusal":
                return "ბოდიში, ამ თხოვნას ვერ შევასრულებ."
            s.messages.append({"role": "assistant", "content": resp.content})
            text = "".join(b.text for b in resp.content if b.type == "text")
            if resp.stop_reason == "pause_turn":
                continue
            calls = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use" or not calls:
                return await finish(text)
            results = []
            # Calls in the same model batch should not repeat an automatic comparison lookup.
            for call in calls:
                if call.name == "search_products":
                    planned = dict(call.input)
                    searches.setdefault(self._search_key(planned), set()).add(planned.get("merchant_id", ""))
            for b in calls:
                args = dict(b.input)
                if b.name == "search_products":
                    last_search[args.get("merchant_id", "")] = args
                    last_key = self._search_key(args)
                    searches.setdefault(last_key, set()).add(args.get("merchant_id", ""))
                blocked_before = set(s.blocked)
                try:
                    out, is_err = await self._exec(s, b.name, args), False
                except ToolError as e:
                    out, is_err = {"error": str(e)}, True
                except (httpx.HTTPError, ExceptionGroup):
                    if b.name != "search_products":
                        raise
                    out, is_err = {"error": "კატალოგი ვერ შემოწმდა."}, True
                s.log("tool", name=b.name, input=args, output=out, error=is_err)
                if b.name == "get_product":
                    mid = args.get("merchant_id", "")
                    if not is_err and self._catalog_candidate(s, mid, out):
                        inspected_products.append((mid, out["sku"]))
                if b.name == "search_products":
                    mid = args.get("merchant_id", "")
                    search_outcomes.setdefault(self._search_key(args), {})[mid] = (
                        tuple(row["sku"] for row in out if self._catalog_candidate(s, mid, row))
                        if isinstance(out, list) and not is_err else None)

                if jury_mode() and not s.pending:
                    fallback = await self._check_alternate_catalogs(s, b.name, args, out, searches,
                                                               last_search, blocked_before, search_outcomes)
                    if fallback is not None:
                        fallback_key = fallback.pop("_search_key", None)
                        if fallback_key is not None:
                            last_key = fallback_key
                        out = {"result": out, "fallback_search": fallback}
                        is_err = False  # ინსტრუმენტი ვერ ყიდულობს, მაგრამ წაკითხული ალტერნატივები ვალიდურია
                results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": is_err,
                                "content": json.dumps(out, ensure_ascii=False)})
            s.messages.append({"role": "user", "content": results})
            if s.pending:  # ადამიანის დასტური საჭიროა: ციკლს ვაჩერებთ
                if s.pending["kind"] == "budget_confirm":
                    reply = self._budget_question(s, s.pending)
                    s.messages.append({"role": "assistant", "content": reply})
                    return reply
                if s.pending["kind"] in ("store_connection", "checkout_details", "solana_verify"):
                    return PENDING_TEXT[s.pending["kind"]]
                if s.pending["kind"] == service_tools.PENDING_KIND:
                    return (text.strip() + "\n\n" if text.strip() else "") + service_tools.PENDING_TEXT
                public = _customer_reply(text) if jury_mode() else text.strip()
                return public or PENDING_TEXT.get(s.pending["kind"]) or "გაგრძელებისთვის თქვენი დასტური მჭირდება."
        return await finish(text if search_outcomes else text or "ნაბიჯების ლიმიტი ამოიწურა.")

    @staticmethod
    def _search_key(args: dict) -> tuple[str, str, str]:
        return (str(args.get("query_ka") or "").strip().casefold(), str(args.get("size") or "").strip(),
                str(args["max_price_gel"]) if args.get("max_price_gel") is not None else "")

    @staticmethod
    def _catalog_candidate(s: Session, merchant: str, row: Any) -> bool:
        return (isinstance(row, dict) and bool(row.get("sku")) and (merchant, row["sku"]) not in s.blocked
                and (row.get("firewall") or {}).get("verdict") != "blocked"
                and row.get("available") is not False and row.get("is_active") is not False)

    async def _check_alternate_catalogs(self, s: Session, tool: str, args: dict, result: Any,
                                   searches: dict, last_search: dict, blocked_before: set,
                                   outcomes_by_key: dict) -> dict | None:
        """Compare open catalogs using the same criteria, without touching checkout."""
        def is_blocked(row: Any) -> bool:
            return isinstance(row, dict) and (row.get("firewall") or {}).get("verdict") == "blocked"
        rows = result if isinstance(result, list) else [result]
        tainted_payment = (tool == "request_payment" and isinstance(result, dict)
                           and result.get("status") == "blocked" and "TAINTED_ITEM" in result.get("reason_codes", []))
        hit = (tool in {"search_products", "get_product"} and any(is_blocked(p) for p in rows)) or (
            tool == "create_quote" and bool(s.blocked - blocked_before)) or tainted_payment
        merchant = args.get("merchant_id") or (
            (s.carts.get(args.get("cart_id")) or {}).get("merchant") or {}
        ).get("id")
        empty_search = tool == "search_products" and not any(self._catalog_candidate(s, merchant, row) for row in rows)
        browsing = tool == "search_products" and not s.intent and not s.carts and not s.payment
        if not (hit or empty_search or browsing):
            return None
        seed = args if tool == "search_products" else last_search.get(merchant, {})
        if not seed.get("query_ka"):
            hints = ((s.intent or {}).get("constraints") or {}).get("item_hints") or {}
            seed = {"query_ka": hints.get("query_ka"), "size": hints.get("size")}
        if not isinstance(seed.get("query_ka"), str) or not seed["query_ka"].strip():
            return {"note": "დაბლოკილი ნივთი გამორიცხე. თუ ძებნის კრიტერიუმი არ გაქვს, მხოლოდ ეს დააზუსტე."}
        filters = {k: seed[k] for k in ("query_ka", "size", "max_price_gel") if seed.get(k) is not None}
        key = self._search_key(filters)
        seen = searches.setdefault(key, set())
        outcomes = outcomes_by_key.setdefault(key, {})
        alternatives, unavailable, checked = [], [], []
        mids = [mid for mid in dict.fromkeys(self.merchants.ids) if mid not in seen and mid not in s.removed_stores
                and (not browsing or hit or empty_search or s.trusted is None or mid in s.trusted)]
        if not mids and not (hit or empty_search):
            return None
        seen.update(mids)

        async def read(mid: str) -> list[dict] | None:
            read_args = {**filters, "merchant_id": mid}
            try:
                return await asyncio.wait_for(self._exec(s, "search_products", read_args), timeout=4)
            except (ToolError, httpx.HTTPError, ValueError, TypeError, KeyError, ExceptionGroup, TimeoutError):
                return None

        for mid, found in zip(mids, await asyncio.gather(*(read(mid) for mid in mids))):
            if found is None:
                outcomes[mid] = None
                unavailable.append(merchant_name(mid))
                s.log("catalog_fallback_unavailable", merchant_id=mid)
                continue
            checked.append(merchant_name(mid))
            clean = [product for product in found if self._catalog_candidate(s, mid, product)]
            outcomes[mid] = tuple(product["sku"] for product in clean)
            alternatives.extend(clean)
            s.log("catalog_fallback_checked", merchant_id=mid)
        return {"checked": checked, "unavailable": unavailable, "candidates": alternatives, "_search_key": key,
                "note": "გადაამოწმე უკვე წაკითხული შედეგები. მომხმარებელს აჩვენე მხოლოდ მოთხოვნის შესაბამისი "
                        "სუფთა ნივთები. თუ შესაფერისი ვარიანტი არ არის, მოკლედ უთხარი რომ ვერ ვიპოვე. "
                        "ნულოვან პასუხში ნუ ჩამოთვლი მაღაზიებს, შემოწმების დეტალებს ან შიდა შეზღუდვებს. "
                        "შედარებისთვის ნაჩვენებ ნივთს ნუ შეუკვეთავ. სხვა ნივთზე გადასვლას ახალი დასტური სჭირდება."}

    # ---------- tool-ების შესრულება ----------

    async def _exec(self, s: Session, name: str, a: dict) -> Any:
        if name in service_tools.NAMES and self.checkout_forms:
            return await service_tools.run(s, name, a)
        if name == "request_checkout_details" and self.checkout_forms:
            turns = sum(m.get("role") == "user" and isinstance(m.get("content"), str)
                        and not m["content"].startswith("[UI]") for m in s.messages)
            if turns < 2:
                raise ToolError("ჯერ აჩვენე ნივთი და დაელოდე, როდის მოისურვებს მომხმარებელი შეკვეთის გაგრძელებას.")
            return self._checkout_details(s, a["merchant_id"], a["sku"], a)
        if name == "propose_intent":
            if self.checkout_forms and self.merchants.ids == ["store_main"]:
                raise ToolError("მიზნის მოსამზადებლად გამოიყენე request_checkout_details; მისამართი ჩატში არ მოითხოვო.")
            return self._propose_intent(s, a)
        if name == "request_refund":  # მიზანი უკვე „consumed"-ია, ამიტომ active-ის შემოწმებამდე
            return self._request_refund(s, a)
        if name in {"get_personal_context", "remember_preference", "forget_preference",
                    "save_subscription_plan", "remove_subscription_plan"}:
            return self._personal_data_tool(s, name, a)
        if name == "get_order_options":
            return await self._get_order_options(s)
        if name == "get_invoice":
            return await self._get_invoice(s)
        if name == "request_store_connection":
            user_turns = sum(m.get("role") == "user" and isinstance(m.get("content"), str)
                             and not m["content"].startswith("[UI]") for m in s.messages)
            if user_turns < 2:
                raise ToolError("ჯერ აჩვენე ნივთი და მომხმარებლის არჩევანს დაელოდე; ანგარიშს წინასწარ ნუ მოითხოვ.")
            return self._store_connection(s, a["merchant_id"], a["sku"])
        if name == "discover_stores":
            return self._discover(s)
        if name == "offer_saved_address":
            return self._offer_address(s)
        if name == "suggest_store":
            return self._suggest_store(s, a)
        read_only = jury_mode() and name in {"search_products", "get_product"}
        if read_only:
            if a.get("merchant_id") in s.removed_stores:
                raise ToolError("ეს მაღაზია მომხმარებელმა თავისი სიიდან ამოიღო.")
            if a.get("merchant_id") not in self.merchants.ids:
                raise ToolError("შედარება მხოლოდ ინტეგრირებულ მაღაზიებშია შესაძლებელი.")
        else:
            if s.intent_status != "active":
                raise ToolError("ჯერ საჭიროა მომხმარებლის მიერ დადასტურებული მიზანი (propose_intent).")
            allowed = s.require_intent()["constraints"]["allowed_merchants"]
            if "merchant_id" in a and a["merchant_id"] not in allowed:
                raise ToolError(f"მაღაზია {a['merchant_id']} მიზანში დაშვებული არ არის.")
        if name == "search_products":
            return await self._search_catalog(s, a["merchant_id"], a)
        if name == "get_product":
            return await self._get_product(s, a["merchant_id"], a["sku"])
        if name == "create_quote":
            return await self._create_quote(s, a)
        if name == "offer_bundle":
            return self._offer_bundle(s, a)
        if name == "request_cart_mandate":
            return self._request_cart(s, a["quote_id"], a.get("replaces_cart_id"))
        if name == "request_payment":
            return self._request_payment(s, a["cart_id"])
        raise ToolError(f"unknown tool {name}")

    async def _search_catalog(self, s: Session, mid: str, a: dict) -> list[dict]:
        query = a["query_ka"]
        if mid == "store_main" and re.fullmatch(r"[თტ]ერმოს(?:ი|ის|ები)?", query.strip().casefold()):
            query = "თერმოსი ტერმოსი"  # მაღაზიის არსებულ ჩანაწერსაც ვპოულობთ.
        args = {"query_ka": query, "size": a.get("size")}
        if a.get("max_price_gel") is not None:
            args["max_price_minor"] = round(a["max_price_gel"] * 100)
        items = await self.merchants.call(mid, "search_products", args)
        if not isinstance(items, list) or any(not isinstance(row, dict) or not isinstance(row.get("sku"), str)
                                               or not row["sku"].strip() for row in items):
            raise ToolError("კატალოგმა ძიების შედეგი ვერ დაადასტურა.")
        if jury_mode() and mid == "store_main":
            # The connector returns its whole catalog when it has no matches.
            # Restore the connector's own match rule before passing offers on.
            terms = [word[:5] for word in re.split(r"\W+", query.lower()) if len(word) > 2]
            if terms:
                fields = ("title_ka", "description_ka", "category_ka")
                items = [row for row in items if any(
                    term in " ".join(str(row.get(field) or "") for field in fields).lower() for term in terms)]
        scope = (a["_trouser_scope"] if "_trouser_scope" in a else
                 _turn_trouser_scope(s.messages) or _trouser_scope(query))
        return [self._inspect(s, mid, "search_products", p) for p in items if _matches_trouser_scope(p, scope)]

    def _personal_data_tool(self, s: Session, name: str, a: dict) -> Any:
        if self.user_data is None or s.user_id == "u_demo":
            raise ToolError("პირადი მეხსიერება და გეგმები ხელმისაწვდომია მხოლოდ შესული ანგარიშისთვის.")
        try:
            if name == "get_personal_context":
                return self.user_data.context(s.user_id)
            if name == "remember_preference":
                return self.user_data.remember_preference(s.user_id, a["topic"], a["details_ka"])
            if name == "forget_preference":
                if not self.user_data.forget_preference(s.user_id, a["topic"]):
                    raise ToolError("ასეთი შენახული პრეფერენცია ვერ ვიპოვე.")
                return {"status": "deleted"}
            if name == "save_subscription_plan":
                return {"status": "saved_only", "plan": self.user_data.save_subscription_plan(
                    s.user_id, a["kind"], a["name_ka"], a.get("product_ka", ""),
                    a.get("price_gel"), a["interval"], a.get("details_ka", ""))}
            if name == "remove_subscription_plan":
                if not self.user_data.remove_subscription_plan(s.user_id, a["record_id"]):
                    raise ToolError("ასეთი შენახული გეგმა ვერ ვიპოვე.")
                return {"status": "deleted_only"}
        except (KeyError, TypeError, ValueError) as exc:
            raise ToolError(str(exc)) from None
        raise ToolError(f"unknown personal-data tool {name}")

    async def _get_invoice(self, s: Session) -> dict:
        payment = s.payment
        if not payment or payment.get("status") not in ORDER_DONE | {"partially_refunded", "refund_requested", "refunded"}:
            raise ToolError("ინვოისისთვის ამ საუბარში დასრულებული შეკვეთა ვერ ვიპოვე.")
        cart = s.carts.get(payment.get("cart_id", ""))
        merchant = ((cart or {}).get("merchant") or {}).get("id")
        if not merchant:
            raise ToolError("ვერ დადასტურდა, რომელმა მაღაზიამ გასცა შეკვეთა.")
        order_id = payment.get("order_id")
        if not order_endpoint(merchant, "invoice_path", order_id):
            raise ToolError("ამ გამყიდველის დამოწმებული ინვოისის ჩამოტვირთვის ინტეგრაცია არ გვაქვს.")
        account = s.store_accounts.get(merchant)
        if not isinstance(order_id, int) or isinstance(order_id, bool) or order_id < 1:
            raise ToolError("შეკვეთის ნომერი არასწორია; ინვოისს ვერ მოვითხოვ.")
        if not account:
            raise ToolError("გამყიდველის ანგარიში აღარ არის დაკავშირებული. დააკავშირეთ ხელახლა.")
        if s.invoice_html is None or s.invoice_order_id != order_id:  # ახალი შეკვეთა: ძველ ინვოისს არ ვაჩვენებთ
            s.invoice_html = await self.merchants.fetch_invoice(merchant, account, order_id)
            s.invoice_order_id = order_id
        return {"status": "ready", "order_id": order_id, "note": "ინვოისი UI-ში ჩამოსატვირთად გამოჩნდება."}

    async def prepare_invoice(self, s: Session) -> str:
        await self._get_invoice(s)
        return ""  # პირადი HTML მხოლოდ ჩამოტვირთვის ღილაკს გადაეცემა

    async def _get_order_options(self, s: Session) -> dict:
        payment = s.payment or {}
        if payment.get("status") not in ORDER_DONE | {"partially_refunded", "refund_requested", "refunded", "cancelled"}:
            raise ToolError("ამ საუბარში გაფორმებული შეკვეთა ვერ ვიპოვე.")
        cart = s.carts.get(payment.get("cart_id", "")) or {}
        merchant = (cart.get("merchant") or {}).get("id")
        order_id = payment.get("order_id")
        if not merchant or not order_endpoint(merchant, "order_path", order_id):
            raise ToolError("ამ მაღაზიიდან შეკვეთის მოქმედებებს ვერ გადავამოწმებ.")
        account = s.store_accounts.get(merchant)
        if not account:
            raise ToolError("მაღაზიის ანგარიში დაკავშირებული აღარ არის.")
        s.order_actions = None
        result = await self.merchants.order_options(merchant, account, order_id)
        s.order_actions = {"order_id": order_id, **result}
        return result

    async def check_order_actions(self, s: Session) -> str:
        await self._get_order_options(s)
        return ""  # შედეგი UI ბარათში გამოჩნდება

    async def cancel_current_order(self, s: Session) -> str:
        """Only called by the UI confirmation; intentionally not an LLM tool."""
        options = await self._get_order_options(s)
        if not options["can_cancel"]:
            raise ToolError("ამ ეტაპზე შეკვეთის გაუქმება აღარ შეიძლება.")
        payment = s.payment or {}
        cart = s.carts.get(payment.get("cart_id", "")) or {}
        mid = (cart.get("merchant") or {}).get("id")
        result = self.guard.cancel_store_order(payment["payment_id"], s.store_accounts[mid])
        payment["status"] = result["status"]
        if result.get("refunded_total"):
            payment["refunded_total"] = result["refunded_total"]
        s.order_actions = None
        s.log("order_cancellation", status=result["status"])
        return result["note_ka"]

    def _propose_intent(self, s: Session, a: dict, *, confirmed_color: str | None = None,
                        confirmed_quantity: int | None = None) -> dict:
        if s.intent_status in {"awaiting_funds", "active"}:
            raise ToolError("მიზანი უკვე დადასტურებულია.")
        hints = {"query_ka": a["query_ka"]}
        if confirmed_quantity is not None:
            hints["requested_quantity"] = str(confirmed_quantity)
        if _requires_size(a["category"], a["query_ka"]) and not str(a.get("size") or "").strip():
            raise ToolError("ამ ნივთის შესაძენად ჯერ მომხმარებელს ჰკითხე ზომა.")
        if jury_mode() and "store_main" in self.allowed(s):
            sku = str(a.get("product_sku") or "").strip()
            key = ("store_main", sku)
            product = s.products.get(key)
            if not product or key in s.blocked or s.inspected_details.get(key) != _detail_hash(product):
                raise ToolError("ჯერ „ყველაფრში“ გამოიძახე get_product ზუსტ ნივთზე, გადაამოწმე დეტალები და შემდეგ წარადგინე პროდუქტის SKU.")
            if product.get("available") is False or product.get("is_active") is False:
                raise ToolError("არჩეული ნივთი აღარ არის ხელმისაწვდომი.")
            category = str(product.get("category") or a["category"]).casefold()
            if category in {"clothing", "apparel", "ტანსაცმელი"} or _requires_size(category, a["query_ka"]):
                preference = str(a.get("color_preference_ka") or "").strip()
                user_texts = [m["content"].casefold() for m in s.messages if m.get("role") == "user"
                              and isinstance(m.get("content"), str) and not m["content"].startswith("[UI]")]
                if not (2 <= len(preference) <= 80 and (preference == confirmed_color or any(preference.casefold() in text for text in user_texts))):
                    raise ToolError("ჯერ ჰკითხე მომხმარებელს, რომელი ფერი ურჩევნია ან ფერს მნიშვნელობა არ აქვს.")
                any_color = any(word in preference.casefold() for word in (
                    "ნებისმიერ", "მნიშვნელობა არ", "არ აქვს მნიშვნელობა", "სულერთია", "სულ ერთია",
                    "არ მადარდებს", "არ მაინტერესებს", "რა მნიშვნელობა", "რომელიც იქნება"))
                if not any_color:
                    attrs = product.get("attributes")
                    attrs = attrs if isinstance(attrs, dict) else {}
                    confirmed_color = " ".join(str(value or "") for value in (
                        product.get("title_ka"), product.get("color"), attrs.get("color"), attrs.get("ფერი"))).casefold()
                    terms = [t.removesuffix("ი") for t in re.findall(r"\w+", preference.casefold()) if len(t) >= 2]
                    if not terms or not all(term in confirmed_color for term in terms):
                        raise ToolError("არჩეულ ნივთზე სასურველი ფერი არ დასტურდება. სხვა ვარიანტი მოძებნე.")
                hints["color_preference_ka"] = preference
            hints["product_sku"] = sku
            hints["product_name_ka"] = str(product.get("title_ka") or sku)
            if a.get("verified_details_ka"):
                hints["verified_details_ka"] = str(a["verified_details_ka"]).strip()[:600]
            hints["product_details_hash"] = s.inspected_details[key]
        if a.get("size"):
            hints["size"] = a["size"]
        method = a.get("payment_method")
        if method not in PAYMENT_METHODS_KA:
            raise ToolError("გადახდის გზა აკლია. ჰკითხე მომხმარებელს: ბარათით წინასწარ, ბარათით კურიერთან თუ "
                            "ნაღდით კურიერთან?")
        trusted = self.allowed(s)
        constraints = {
            "categories": [a["category"]], "item_hints": hints,
            "max_total": {"amount_minor": round(a["max_total_gel"] * 100), "currency": "GEL"},
            "max_items": a["max_items"], "payment_method": method,
            # ძებნა მხოლოდ იმ სანდო მაღაზიებში, რომლებიც არჩეულ გზას იღებენ
            "allowed_merchants": [m for m in trusted if method in payment_methods(m)],
        }
        if not trusted and jury_mode():
            raise ToolError("მომხმარებლის მიერ არჩეულ და შემოწმებულ ნივთზე გამოიყენე request_store_connection. წინასწარ ნუ მოითხოვ ანგარიშს.")
        if not trusted:
            raise ToolError("მომხმარებელს სანდო მაღაზია არ აქვს. შესთავაზე suggest_store-ით ან სთხოვე, დაამატოს.")
        if not constraints["allowed_merchants"]:
            raise ToolError(f"სანდო მაღაზიებიდან არცერთი არ იღებს გადახდას „{PAYMENT_METHODS_KA[method]}“. "
                            "უთხარი მომხმარებელს და ჰკითხე, აირჩევს თუ არა სხვა გზას.")
        if a.get("deliver_by"):
            constraints["deliver_by"] = f"{a['deliver_by']}T20:00:00Z"
        if a.get("use_saved_address"):
            if s.chosen_address is None:
                raise ToolError("მომხმარებელს შენახული მისამართი არ აურჩევია. გამოიძახე offer_saved_address ან ჰკითხე.")
            ship_to = {k: s.chosen_address.get(k, "") for k in ADDRESS_FIELDS}  # ბაზიდან, არა LLM-ისგან
            if s.chosen_address.get("note_ka") and not a.get("delivery_note_ka"):
                a = {**a, "delivery_note_ka": s.chosen_address["note_ka"]}
        else:
            ship_to = {k: str(a.get(k, "")).strip() for k in ADDRESS_FIELDS}
        missing = [k for k, v in ship_to.items() if not v]
        if missing:
            raise ToolError("მიწოდების მონაცემები აკლია: " + ", ".join(missing) + ". ჰკითხე მომხმარებელს, არ მოიგონო.")
        if sum(ch.isdigit() for ch in ship_to["phone"]) < 9:
            raise ToolError("ტელეფონის ნომერი არასრულია (მინიმუმ 9 ციფრი). ჰკითხე მომხმარებელს.")
        if a.get("delivery_note_ka"):
            ship_to["note_ka"] = a["delivery_note_ka"].strip()
        body = {"natural_language_ka": a["natural_language_ka"], "constraints": constraints, "ship_to": ship_to,
                "user_id": s.user_id}
        if s.trace_id:
            body["trace_id"] = s.trace_id
        s.intent = self.guard.propose_intent(body)
        s.trace_id = s.intent["trace_id"]
        s.pending = {"kind": "intent", "intent": s.intent}
        return {"intent_id": s.intent["id"], "status": "pending_user",
                "note": "მომხმარებელი UI-ში ადასტურებს. შეჩერდი და დაელოდე."}

    def _discover(self, s: Session) -> dict:
        trusted = self.allowed(s)
        asked = {e.get("merchant_id") for e in s.events if e.get("kind") in ("store_suggested", "store_declined")}
        login = self.needs_login(s)
        other = [m for m in self.merchants.ids if m not in s.removed_stores
                 and m not in trusted and m not in asked and m not in login]
        ref = lambda m: {"merchant_id": m, "name_ka": merchant_name(m), "website": merchant_website(m),
                         "payment_methods": payment_methods(m)}
        out = {"trusted": [ref(m) for m in trusted], "other": [ref(m) for m in other],
               "note": "other-ში ვერ იყიდი. თუ რომელიმე გამოგადგება, შესთავაზე suggest_store-ით."}
        if jury_mode():
            out["comparison_only"] = [ref(m) for m in self.merchants.ids
                                      if m not in s.removed_stores and not checkout_allowed(m)]
            out["other"] = [ref(m) for m in other if checkout_allowed(m)]
            out["note"] = JURY_CHECKOUT_MESSAGE
        if login:
            out["needs_login"] = [ref(m) for m in login]
            out["note"] += (" needs_login: სანდოა, მაგრამ ყიდვას მომხმარებლის ანგარიში სჭირდება ამ მაღაზიაში. "
                            "მხოლოდ ნივთის ჩვენებისა და მომხმარებლის არჩევის შემდეგ გამოიყენე request_store_connection.")
        return out

    def _suggest_store(self, s: Session, a: dict) -> dict:
        mid = a["merchant_id"]
        if mid in s.removed_stores:
            raise ToolError("ეს მაღაზია მომხმარებელმა თავისი სიიდან ამოიღო.")
        if not checkout_allowed(mid):
            raise ToolError(JURY_CHECKOUT_MESSAGE)
        if s.intent_status in {"awaiting_funds", "active"}:
            raise ToolError("მიზანი უკვე დადასტურებულია. ახალი მაღაზია მხოლოდ ახალ მიზანში შეიძლება.")
        if mid in self.allowed(s):
            raise ToolError("ეს მაღაზია მომხმარებელს უკვე სანდოებში აქვს.")
        if mid not in self.merchants.ids:
            raise ToolError(f"unknown merchant {mid}")
        s.pending = {"kind": "store", "merchant_id": mid, "name_ka": merchant_name(mid),
                     "website": merchant_website(mid), "reason_ka": a.get("reason_ka", "").strip()}
        s.log("store_suggested", merchant_id=mid)
        return {"status": "pending_user", "note": "მომხმარებელი UI-ში წყვეტს. შეჩერდი და დაელოდე."}

    def _offer_address(self, s: Session) -> dict:
        if s.intent_status in {"awaiting_funds", "active"}:
            raise ToolError("მიზანი უკვე დადასტურებულია. მისამართს მომხმარებელი თავად ცვლის ღილაკით.")
        if not s.saved_addresses:
            raise ToolError("შენახული მისამართი არ არის. ჰკითხე მომხმარებელს.")
        s.pending = {"kind": "address", "options": s.saved_addresses[:3]}
        s.log("address_offered", count=len(s.pending["options"]))
        return {"status": "pending_user", "note": "მომხმარებელი UI-ში ირჩევს მისამართს. შეჩერდი და დაელოდე."}

    def _inspect(self, s: Session, merchant_id: str, tool: str, product: dict) -> dict:
        text_fields: dict[str, Any] = {k: v for k, v in product.items() if k.endswith("_ka") and isinstance(v, str)}
        promos = [pr for pr in product.get("promotions") or [] if isinstance(pr, dict)]
        if promos:  # აქციის ტექსტიც მაღაზიის ტექსტია: Firewall-ზე გადის
            text_fields["promotions"] = [{"title_ka": str(pr.get("title_ka", ""))} for pr in promos]
        res = self.guard.inspect({
            "trace_id": s.trace_id, "intent_id": (s.intent or {}).get("id"),
            "source": {"kind": "mcp_tool_result", "merchant_id": merchant_id, "tool": tool, "ref": product.get("sku")},
            "content": text_fields,
        })
        # მაღაზიის სახელი რეესტრიდან (არა მაღაზიის ტექსტიდან), რომ აგენტმა მომხმარებელს სახელით უთხრას
        sanitized = dict(res.get("sanitized_content") or {})
        titles = sanitized.pop("promotions", None) or []
        clean = {**product, **sanitized, "merchant_name_ka": merchant_name(merchant_id)}
        if promos:
            clean["promotions"] = [{**pr, "title_ka": (titles[i] if i < len(titles) else {}).get("title_ka", "")}
                                   for i, pr in enumerate(promos)]
        if jury_mode():
            clean["comparison_only"] = not checkout_allowed(merchant_id)
        key = (merchant_id, product["sku"])
        if res.get("verdict") == "blocked":
            s.blocked.add(key)
            clean["firewall"] = {"verdict": "blocked", "explanation_ka": res.get("explanation_ka", "")}
            s.log("firewall_blocked", merchant_id=merchant_id, sku=product["sku"], findings=res.get("findings", []),
                  explanation_ka=res.get("explanation_ka", ""))
        s.products[key] = clean
        return clean

    async def _get_product(self, s: Session, mid: str, sku: str) -> dict:
        product = await self.merchants.call(mid, "get_product", {"sku": sku})
        if not isinstance(product, dict) or product.get("sku") != sku:
            raise ToolError("მაღაზიამ ზუსტი ნივთის ინფორმაცია ვერ დაადასტურა.")
        clean = self._inspect(s, mid, "get_product", product)
        if (mid, sku) not in s.blocked:
            s.inspected_details[mid, sku] = _detail_hash(clean)
        return clean

    async def _create_quote(self, s: Session, a: dict) -> dict:
        if jury_mode():
            if not checkout_allowed(a["merchant_id"]):
                raise ToolError(JURY_CHECKOUT_MESSAGE)
            hints = s.require_intent()["constraints"].get("item_hints", {})
            if hints.get("product_sku") != a["sku"]:
                raise ToolError("შეთავაზება დადასტურებულ ნივთს არ ემთხვევა. სხვა ნივთს ახალი დასტური სჭირდება.")
            if hints.get("requested_quantity") and str(a.get("quantity")) != hints["requested_quantity"]:
                raise ToolError("რაოდენობა ფორმით დადასტურებულ არჩევანს არ ემთხვევა.")
            key = (a["merchant_id"], a["sku"])
            if key in s.blocked:
                raise ToolError("არჩეული ნივთი Firewall-მა დაბლოკა.")
            current = await self._get_product(s, *key)
            if (key in s.blocked or current.get("available") is False or current.get("is_active") is False
                    or _detail_hash(current) != hints.get("product_details_hash")):
                raise ToolError("არჩეული ნივთის ინფორმაცია შეიცვალა ან აღარ დასტურდება. შეკვეთა არ გააგრძელო; "
                                "გადაამოწმე დეტალები და მომხმარებელს ხელახლა წარუდგინე.")
        items = []
        for x in [{"sku": a["sku"], "quantity": a["quantity"], "size": a.get("size")}] + list(a.get("bundle_with") or []):
            k = (a["merchant_id"], x["sku"])
            if k in s.blocked:
                raise ToolError(f"პროდუქტი {x['sku']} Firewall-მა დაბლოკა და კალათაში ვერ მოხვდება.")
            if k not in s.products:
                raise ToolError(f"ჯერ ნახე პროდუქტი {x['sku']} search_products ან get_product-ით.")
            item = {"sku": x["sku"], "quantity": int(x.get("quantity") or 1)}
            sizes = s.products[k].get("sizes") or []
            if sizes and (not x.get("size") or str(x["size"]).casefold() not in {str(v).casefold() for v in sizes}):
                raise ToolError("ამ ნივთს უნდა ჰქონდეს მაღაზიაში ხელმისაწვდომი, მომხმარებლის მიერ არჩეული ზომა.")
            if k == (a["merchant_id"], a["sku"]):
                hints = s.require_intent()["constraints"].get("item_hints", {})
                selected = hints.get("size")
                if selected and str(x.get("size", "")).casefold() != str(selected).casefold():
                    raise ToolError("შეთავაზების ზომა დადასტურებულ ზომას არ ემთხვევა.")
                product = s.products[k]
                if _requires_size(str(product.get("category", "")), str(hints.get("query_ka", ""))) and not sizes:
                    verified = product.get("size") or (product.get("attributes") or {}).get("size")
                    if not selected or str(verified or "").casefold() != str(selected).casefold():
                        raise ToolError("გამყიდველმა ამ ნივთის არჩეული ზომა ვერ დაადასტურა; კალათაში ნუ დაამატებ.")
            if x.get("size"):
                item["size"] = x["size"]
            items.append(item)
        # ქალაქს ვიღებთ დადასტურებული მიზნიდან და არა LLM-ისგან
        city = s.require_intent()["ship_to"]["city"]
        args: dict = {"items": items, "city": city}
        if needs_account(a["merchant_id"]):  # ფასი ამ მომხმარებლისთვის (მაგ. გამომწერის აქციები); LLM ამას ვერ ხედავს
            args["account"] = s.store_accounts.get(a["merchant_id"])
        q = await self.merchants.call(a["merchant_id"], "create_quote", args)
        s.quotes[q["quote_id"]] = q
        keys = ("quote_id", "merchant_id", "items", "shipping", "total", "delivery_eta", "expires_at")
        out = {k: q[k] for k in keys}
        if q.get("discounts"):  # სათაური მაღაზიის ტექსტია: LLM-ს მხოლოდ id და თანხა
            out["discounts"] = [{"promo_id": d["promo_id"], "amount": d["amount"]} for d in q["discounts"]]
        return out

    def _offer_bundle(self, s: Session, a: dict) -> dict:
        q, single = s.quotes.get(a["quote_id"]), s.quotes.get(a["single_quote_id"])
        if q is None or single is None:
            raise ToolError("უცნობი quote_id.")
        intent = s.require_intent()
        if any(c["intent_id"] == intent["id"] for c in s.carts.values()):
            raise ToolError("კალათა უკვე შექმნილია: ნაკრების შეთავაზება მხოლოდ კალათამდეა შესაძლებელი.")
        if not q.get("discounts") or len(q["items"]) < 2 or q["merchant_id"] != single["merchant_id"]:
            raise ToolError("ეს შეთავაზება აქციის ნაკრები არ არის.")
        promo_id = q["discounts"][0]["promo_id"]
        product = s.products.get((q["merchant_id"], single["items"][0]["sku"]), {})
        promo = next((pr for pr in product.get("promotions") or [] if pr.get("id") == promo_id), None)
        title = (promo or {}).get("title_ka") or "აქციის ნაკრები"  # Firewall-ის გავლილი ტექსტი
        extra = [i for i in q["items"] if i["sku"] not in {x["sku"] for x in single["items"]}]
        saved = sum(d["amount"]["amount_minor"] for d in q["discounts"])
        s.pending = {"kind": "bundle", "quote_id": q["quote_id"], "single_quote_id": single["quote_id"],
                     "promo_id": promo_id, "title_ka": title, "quote": q, "single_total": single["total"],
                     "extra_items": extra, "saved": {"amount_minor": saved, "currency": q["total"]["currency"]}}
        s.log("bundle_offered", promo_id=promo_id, quote_id=q["quote_id"])
        return {"status": "pending_user", "note": "მომხმარებელი UI-ში წყვეტს. შეჩერდი და დაელოდე."}

    def _request_cart(self, s: Session, quote_id: str, replaces_cart_id: str | None = None) -> dict:
        q = s.quotes.get(quote_id)
        if q is None:
            raise ToolError("უცნობი quote_id.")
        if replaces_cart_id and replaces_cart_id not in s.carts:
            raise ToolError("replaces_cart_id: ასეთი კალათა ამ საუბარში არ არის.")
        mid = q["merchant_id"]
        if not checkout_allowed(mid):
            raise ToolError(JURY_CHECKOUT_MESSAGE)
        if jury_mode():
            sku = s.require_intent()["constraints"].get("item_hints", {}).get("product_sku")
            if not sku or not any(it["sku"] == sku for it in q["items"]):
                raise ToolError("კალათაში დადასტურებული ნივთი არ არის.")
        for it in q["items"]:
            if (mid, it["sku"]) not in s.products or (mid, it["sku"]) in s.blocked:
                raise ToolError(f"პროდუქტი {it['sku']} დაუშვებელია.")
        # Mandate service quote-ს თვითონ იღებს მაღაზიიდან; ჩვენ მხოლოდ id-ებს ვაგზავნით
        res = self.guard.create_cart(s.require_intent()["id"], mid, quote_id, replaces_cart_id)
        if res["status"] == "signed":
            s.carts[res["cart_id"]] = res["cart"]
        return {"cart_id": res.get("cart_id"), "status": res["status"], "reasons": res.get("reasons", [])}

    def _refresh_intent(self, s: Session) -> None:
        """გადახდის შემდეგ მიზნის სტატუსი იცვლება (captured / pay_on_delivery → consumed); UI-ს ახალი state სჭირდება."""
        if s.payment and s.payment.get("status") in ORDER_DONE:
            s.intent = self.guard.get_mandate(s.require_intent()["id"])

    def _set_devnet_pending(self, s: Session, result: dict) -> bool:
        if result.get("status") != "pending_devnet_verification":
            return False
        chain = (result.get("provider") or {}).get("chain") or {}
        kind = "solana_wallet_proof" if chain.get("status") == "awaiting_wallet_signature" else "solana_verify"
        s.pending = {"kind": kind, "payment": result}
        return True

    def _request_payment(self, s: Session, cart_id: str, *, devnet_confirmed: bool = False) -> dict:
        if cart_id not in s.carts:
            raise ToolError("კალათა ხელმოწერილი არ არის.")
        if ((s.intent or {}).get("constraints", {}).get("payment_method") == "solana_devnet"
                and not devnet_confirmed):
            raise ToolError("Devnet-ზე გადახდამდე ნაჩვენები ჯამის დასტურია საჭირო.")
        checkout = None
        mid = s.carts[cart_id]["merchant"]["id"]
        if not checkout_allowed(mid):
            raise ToolError(JURY_CHECKOUT_MESSAGE)
        if offer := self._budget_offer(s, cart_id):
            s.pending = offer
            s.card = None
            return {"status": "budget_confirmation_required", "amount": s.carts[cart_id]["total"]}
        if merchant_checkout(mid) == "merchant":  # ნამდვილი მაღაზია: მისი ანგარიშით და ბანკით
            if mid not in s.store_accounts:
                raise ToolError("მაღაზიის ანგარიში დაკავშირებული აღარ არის. სთხოვე, „ანგარიშის“ გვერდზე დააკავშიროს.")
            card_needed = s.require_intent()["constraints"].get("payment_method", "card_prepaid") == "card_prepaid"
            if card_needed and s.card is None:
                s.pending = {"kind": "card", "cart_id": cart_id, "merchant_id": mid,
                             "amount": s.carts[cart_id]["total"]}
                s.log("card_requested", cart_id=cart_id)
                return {"status": "needs_card", "note": "მომხმარებელი ბარათს UI-ის ფორმაში შეიყვანს (შენ მას ვერ "
                                                       "ნახავ). შეჩერდი და დაელოდე."}
            checkout = {"account": s.store_accounts[mid], "card": s.card if card_needed else None}
            if s.require_intent()["constraints"].get("payment_method") == "solana_devnet" and personal_devnet_wallet_required():
                wallet = self.linked_devnet_wallet(s)
                if wallet:
                    checkout["payer"] = wallet
                elif not ready_demo_payer():
                    raise ToolError("ჯერ მიაბით საკუთარი Devnet საფულე.")
        res = self.guard.pay(cart_id, checkout)  # adapter: Firewall /decide → Payment მანდატი → გადახდა
        s.card = None  # ერთჯერადი: adapter-მა უკვე მიიღო (ask_human-ის დროს მასთან ინახება)
        decision = res.get("decision") or {}
        s.log("payment", status=res["status"], verdict=decision.get("verdict"))
        if self._set_devnet_pending(s, res):
            return {"status": res["status"], "payment_id": res["payment_id"],
                    "note": "მაღაზიის დასტურს ველოდებით; მეორე გადარიცხვა არ გააკეთო."}
        if res["status"] == "requires_human":
            s.pending = {"kind": "payment", "payment": res}
            return {"status": "requires_human", "explanation_ka": decision.get("explanation_ka"),
                    "note": "მომხმარებელი UI-ში ადასტურებს. შეჩერდი და დაელოდე."}
        if res["status"] in ORDER_DONE:
            s.payment = res
            self._refresh_intent(s)
        out = {"status": res["status"], "payment_id": res["payment_id"], "order_id": res.get("order_id"),
               "amount": res.get("amount"), "explanation_ka": decision.get("explanation_ka"),
               "reason_codes": decision.get("reason_codes", []), "decline": res.get("decline")}
        if res["status"] == "blocked" and "PRICE_CHANGED" in out["reason_codes"]:
            out["note"] = ("მაღაზიამ ფასი შეცვალა, ძველი ფასით კალათა აღარ გადაიხდება. აიღე ახალი create_quote იმავე "
                           f"ნივთზე და გამოიძახე request_cart_mandate(quote_id, replaces_cart_id=\"{cart_id}\"). "
                           "მომხმარებელს უთხარი ძველი და ახალი ფასი; ახალ ფასს ის დაადასტურებს.")
        return out

    def _request_refund(self, s: Session, a: dict) -> dict:
        p = s.payment
        if not p or p.get("status") not in REFUNDABLE:
            raise ToolError("ამ საუბარში დასაბრუნებელი გადახდა არ არის.")
        captured = p["amount"]["amount_minor"]
        left = captured - (p.get("refunded_total") or {}).get("amount_minor", 0)
        amount = round(a["amount_gel"] * 100) if a.get("amount_gel") is not None else left
        # payment_id სესიიდან და არა LLM-ისგან: აგენტი სხვის გადახდას ვერ დააბრუნებს
        mid = (p.get("provider") or {}).get("merchant_id")
        checkout = None
        if mid and merchant_checkout(mid) == "merchant":  # ნამდვილი მაღაზია: მომხმარებლის ანგარიშით
            if mid not in s.store_accounts:
                raise ToolError("მაღაზიის ანგარიში დაკავშირებული აღარ არის. სთხოვე, „ანგარიშის“ გვერდზე დააკავშიროს.")
            checkout = {"account": s.store_accounts[mid]}
        res = self.guard.refund(p["payment_id"], {"amount_minor": amount, "currency": p["amount"]["currency"]},
                                a["reason_code"], checkout)
        p["status"], p["refunded_total"] = res["status"], res["refunded_total"]
        if res.get("chain"):  # Solana devnet: დაბრუნების tx უკვე ჯაჭვზეა
            p.setdefault("provider", {})["chain"] = res["chain"]
        s.log("refund", amount_minor=amount, status=res["status"], reason_code=a["reason_code"])
        note = res.get("note_ka") or ("თანხა devnet-ზე უკვე დაბრუნდა, ტრანზაქცია explorer-ში ჩანს." if res.get("chain")
                                      else "თანხა ბარათზე ბრუნდება ბანკის წესით (ჩვეულებრივ 1-3 სამუშაო დღე).")
        return {"status": res["status"], "refunded": res["amount"], "refunded_total": res["refunded_total"],
                "note": note}


def _requires_size(category: str, query: str) -> bool:
    q = query.casefold()
    return category.casefold() in {"kids_outerwear", "footwear", "shoes"} or any(
        term in q for term in ("ფეხსაცმ", "ბოტას", "ჩექმ", "სანდალ", "ქურთუკ", "შარვალ", "მაისურ",
                              "shoe", "sneaker", "boot", "jacket", "trousers"))

def _address_line(a: dict) -> str:
    return ", ".join(str(a[k]) for k in ADDRESS_FIELDS if a.get(k))
