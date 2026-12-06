"""აგენტის ჟურნალი (Session.events) → მოკლე ქართული ხაზები UI-ის „რა ხდება შიგნით" პანელისთვის."""
from dataclasses import dataclass
from typing import Literal

from ui.format import ORDER_DONE, PAYMENT_STATUS_KA, day, gel, store

Tone = Literal["info", "ok", "warn", "block"]


@dataclass
class Line:
    icon: str
    text: str
    tone: Tone = "info"


def _tool(e: dict) -> Line | None:
    name, a, out = e["name"], e.get("input", {}), e.get("output")
    if e.get("error"):
        msg = out.get("error", "") if isinstance(out, dict) else str(out)
        return Line("⛔", f"{name}: {msg}", "block")
    if name == "propose_intent":
        return Line("📝", "მიზანი შედგა და ელოდება თქვენს დასტურს")
    if name == "discover_stores" and isinstance(out, dict):
        return Line("🏪", f"მაღაზიები: {len(out.get('trusted', []))} სანდო, {len(out.get('other', []))} სხვა ნაპოვნი")
    if name == "search_products":
        n = len(out) if isinstance(out, list) else 0
        return Line("🔎", f"ძებნა მაღაზიაში „{store(a.get('merchant_id', ''))}“: {n} პროდუქტი")
    if name == "get_product":
        return Line("📄", f"პროდუქტის დეტალები: {a.get('sku')}")
    if name == "create_quote" and isinstance(out, dict):
        return Line("🧾", f"შეთავაზება „{store(out.get('merchant_id', ''))}“-დან: {gel(out.get('total'))}, "
                         f"მიწოდება {day(out.get('delivery_eta'))}")
    if name == "request_cart_mandate" and isinstance(out, dict):
        if out.get("status") == "signed":
            return Line("✍️", "კალათის მანდატი ხელმოწერილია (ფასი მაღაზიიდან, არა აგენტისგან)", "ok")
        codes = ", ".join(r.get("code", "") for r in out.get("reasons", []))
        return Line("⛔", f"კალათა უარყოფილია: {codes}", "block")
    if name == "request_payment" and isinstance(out, dict):
        st = out.get("status", "")
        tone: Tone = "ok" if st in ORDER_DONE else "warn" if st == "requires_human" else "block"
        return Line("💸", f"გადახდა: {PAYMENT_STATUS_KA.get(st, st)}", tone)
    return None


def describe(e: dict) -> Line | None:
    kind = e.get("kind")
    if kind == "tool":
        return _tool(e)
    if kind == "firewall_blocked":
        why = e.get("explanation_ka") or "საეჭვო ინსტრუქცია პროდუქტის ტექსტში"
        return Line("🛡️", f"Firewall-მა დაბლოკა {e.get('sku')} („{store(e.get('merchant_id', ''))}“): {why}", "block")
    if kind == "intent_approved":
        return Line("✅", "თქვენ დაადასტურეთ მიზანი, მანდატი ხელმოწერილია", "ok")
    if kind == "intent_rejected":
        return Line("✋", "თქვენ მიზანი არ დაადასტურეთ", "warn")
    if kind == "store_suggested":
        return Line("🏪", f"აგენტმა იპოვა მაღაზია „{store(e.get('merchant_id', ''))}“ და გეკითხებათ")
    if kind == "store_added":
        return Line("➕", f"„{store(e.get('merchant_id', ''))}“ დაემატა თქვენს სანდო მაღაზიებს", "ok")
    if kind == "store_declined":
        return Line("✋", f"„{store(e.get('merchant_id', ''))}“ სანდოებში არ დაემატა", "warn")
    if kind == "bundle_offered":
        return Line("🏷️", "აგენტმა აქციის ნაკრები შემოგთავაზათ და გეკითხებათ")
    if kind == "bundle_accepted":
        return Line("🏷️", "თქვენ ნაკრებს დაეთანხმეთ" + (", მიზანი განახლდება" if e.get("new_intent") else ""), "ok")
    if kind == "bundle_declined":
        return Line("✋", "თქვენ ნაკრებზე უარი თქვით: მხოლოდ ერთი ნივთი", "warn")
    if kind == "intent_replaced":
        return Line("🔁", "ახალი მიზანი დადასტურდა, ძველი გაუქმდა", "ok")
    if kind == "address_offered":
        return Line("📍", "აგენტმა შენახული მისამართი შემოგთავაზათ")
    if kind == "address_reused":
        return Line("📍", "თქვენ აირჩიეთ შენახული მისამართი", "ok")
    if kind == "address_new":
        return Line("📍", "თქვენ ახალი მისამართი აირჩიეთ")
    if kind == "address_changed":
        return Line("🔁", "მისამართი შეიცვალა: ძველი მიზანი გაუქმდა, ახალი დასტურს ელოდება", "warn")
    if kind == "card_requested":
        return Line("💳", "მაღაზია ბარათით გადახდას ელოდება: მონაცემებს თქვენ შეიყვანთ")
    if kind == "card_added":
        return Line("💳", f"ბარათი შეიყვანეთ (…{e.get('last4', '')}); აგენტი მას ვერ ხედავს", "ok")
    if kind == "card_declined_by_user":
        return Line("✋", "ბარათის შეყვანა გააუქმეთ, გადახდა არ მოხდა", "warn")
    if kind == "payment_abandoned":
        return Line("✋", "გადახდა შეჩერდა: მისამართის შეცვლის გამო კალათა გაუქმდა", "warn")
    if kind == "hold":
        hold = e.get("hold", {})
        if hold.get("status") == "failed":
            why = (hold.get("decline") or {}).get("message_ka") or "ბანკმა უარყო"
            return Line("💳", f"ბარათზე {gel(hold.get('amount'))} ვერ დაიბლოკა: {why}", "block")
        if hold.get("status") != "held":
            return Line("💳", f"ბანკის გვერდზე დასადასტურებელია {gel(hold.get('amount'))}", "warn")
        return Line("💳", f"ბარათზე დაიბლოკა {gel(hold.get('amount'))} (ჩამოიჭრება მხოლოდ ყიდვისას)", "ok")
    if kind == "refund":
        if e.get("status") == "refund_requested":
            return Line("↩️", f"მაღაზიას გაეგზავნა თანხის დაბრუნების მოთხოვნა ({gel(e.get('amount_minor'))})", "ok")
        if e.get("status") == "cancelled":
            return Line("↩️", "შეკვეთა მაღაზიაში გაუქმდა", "ok")
        return Line("↩️", f"Firewall-მა დაუშვა, ბარათზე ბრუნდება {gel(e.get('amount_minor'))}", "ok")
    if kind == "order_status":
        return Line("📦", f"შეკვეთის სტატუსი მაღაზიაში: {STORE_STATUS_KA.get(e.get('status'), e.get('status'))}", "ok")
    if kind == "payment_human":
        return Line("🙋", "თქვენ დაადასტურეთ გადახდა" if e.get("approve") else "თქვენ უარყავით გადახდა",
                    "ok" if e.get("approve") else "warn")
    return None


STORE_STATUS_KA = {"awaiting_payment": "გადახდის მოლოდინში", "new": "მიღებულია", "confirmed": "დადასტურებულია",
                   "delivering": "გზაშია", "delivered": "მიტანილია", "cancelled": "გაუქმებულია"}


def lines(events: list[dict]) -> list[Line]:
    return [x for x in (describe(e) for e in events) if x is not None]
