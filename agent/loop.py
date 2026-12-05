"""Shopping Agent: საკუთარი tool-use ციკლი Claude Messages API-ზე (ფრეიმვორკის გარეშე).

უსაფრთხოების დიზაინი:
- LLM ფასებს და კალათას თვითონ ვერ „წერს": quote მაღაზიიდან მოდის და იხსნება მხოლოდ quote_id-ით,
  კალათის მანდატს Mandate service ქმნის intent-ის შეზღუდვებით.
- მაღაზიის ყოველი პასუხი ჯერ Firewall-ის /firewall/inspect-ზე გადის; LLM მხოლოდ sanitized ტექსტს ხედავს,
  დაბლოკილი SKU-ები კი create_quote-ზე უარყოფილია.
- ადამიანის დასტური (intent / ask_human გადახდა) ციკლს აჩერებს; UI აგრძელებს.
- v0.2: კალათისთვის აგენტი მხოლოდ quote_id-ს აგზავნის (ფასს Mandate service მაღაზიიდან იღებს),
  გადახდისთვის კი მხოლოდ cart_id-ს Payment adapter-ზე. Firewall-ს adapter იძახებს და არა აგენტი.
"""
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from common.merchants import merchant_name

from .clients import Guard, Merchants, ToolError
from .prompts import system_prompt

MAX_STEPS = 20
REFUNDABLE = {"captured", "partially_refunded"}
MODEL = os.getenv("AGENT_MODEL", "claude-opus-5-5")

LLM = Callable[[str, list, list], Any]  # (system, messages, tools) -> Message

# LLM ზოგჯერ მხოლოდ tool-ს იძახებს ტექსტის გარეშე: ჩატი ცარიელი რომ არ დარჩეს
PENDING_TEXT = {
    "intent": "მიზანი და მისამართი შევადგინე. გადაამოწმეთ ბარათზე და დაადასტურეთ, მერე დავიწყებ ძებნას.",
    "funding": "დაადასტურეთ ბარათი ბანკის გვერდზე, მერე გავაგრძელებ.",
    "payment": "საუკეთესო ვარიანტი ვიპოვე. გადახდამდე თქვენი დასტური მჭირდება.",
}


def _tools(merchant_ids: list[str]) -> list[dict]:
    mid = {"type": "string", "enum": merchant_ids}
    return [
        {"name": "propose_intent",
         "description": "მომხმარებლის მიზნის ჩამოყალიბება შეზღუდვებით. მომხმარებელი დაადასტურებს UI-ში.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "natural_language_ka": {"type": "string", "description": "მომხმარებლის თხოვნა სიტყვასიტყვით"},
             "category": {"type": "string", "description": "მაგ. kids_outerwear"},
             "query_ka": {"type": "string"},
             "size": {"type": "string"},
             "max_total_gel": {"type": "number", "description": "ბიუჯეტი ლარში, მიწოდების ჩათვლით"},
             "max_items": {"type": "integer", "minimum": 1},
             "deliver_by": {"type": "string", "description": "YYYY-MM-DD ან ცარიელი"},
             "recipient_ka": {"type": "string", "description": "მიმღების სახელი და გვარი, როგორც მომხმარებელმა თქვა"},
             "phone": {"type": "string", "description": "მიმღების ტელეფონი, მაგ. 599 12 34 56"},
             "city": {"type": "string", "description": "ქალაქი, მაგ. თბილისი, ბათუმი, ქუთაისი"},
             "address_ka": {"type": "string", "description": "ქუჩა, სახლი, ბინა/სადარბაზო"},
             "delivery_note_ka": {"type": "string", "description": "კურიერისთვის შენიშვნა (არასავალდებულო)"}},
             "required": ["natural_language_ka", "category", "query_ka", "max_total_gel", "max_items",
                          "recipient_ka", "phone", "city", "address_ka"]}},
        {"name": "search_products", "description": "მაღაზიაში ძებნა.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "merchant_id": mid, "query_ka": {"type": "string"}, "size": {"type": "string"},
             "max_price_gel": {"type": "number"}}, "required": ["merchant_id", "query_ka"]}},
        {"name": "get_product", "description": "პროდუქტის დეტალები.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "merchant_id": mid, "sku": {"type": "string"}}, "required": ["merchant_id", "sku"]}},
        {"name": "create_quote", "description": "ფასის შეთავაზება მაღაზიიდან არჩეულ ნივთზე.",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "merchant_id": mid, "sku": {"type": "string"}, "size": {"type": "string"},
             "quantity": {"type": "integer", "minimum": 1}}, "required": ["merchant_id", "sku", "quantity"]}},
        {"name": "request_cart_mandate", "description": "კალათის მანდატი შეთავაზებაზე (quote_id).",
         "input_schema": {"type": "object", "additionalProperties": False, "properties": {
             "quote_id": {"type": "string"}}, "required": ["quote_id"]}},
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
    ]


@dataclass
class Session:
    messages: list = field(default_factory=list)
    trace_id: str | None = None
    intent: dict | None = None
    products: dict[tuple[str, str], dict] = field(default_factory=dict)  # (merchant, sku) → sanitized
    blocked: set[tuple[str, str]] = field(default_factory=set)
    quotes: dict[str, dict] = field(default_factory=dict)
    carts: dict[str, dict] = field(default_factory=dict)
    payment: dict | None = None
    pending: dict | None = None      # {"kind": "intent"|"funding"|"payment", ...} UI-სთვის
    events: list[dict] = field(default_factory=list)  # ჟურნალი UI-სთვის

    def log(self, kind: str, **data) -> None:
        self.events.append({"kind": kind, **data})

    def require_intent(self) -> dict:
        if self.intent is None:
            raise ToolError("ჯერ საჭიროა მიზანი (propose_intent).")
        return self.intent

    @property
    def intent_status(self) -> str | None:
        return (self.intent or {}).get("state", {}).get("status")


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
                 today: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.guard, self.merchants = guard, merchants
        self.llm = llm or default_llm()
        self.today = today
        self.tools = _tools(merchants.ids)

    # ---------- საჯარო API (UI) ----------

    async def send(self, s: Session, text: str) -> str:
        s.messages.append({"role": "user", "content": text})
        return await self._run(s)

    async def approve_intent(self, s: Session, approve: bool) -> str:
        """UI: მომხმარებელმა Intent-ის ბარათზე „ვადასტურებ" ან „არა" დააჭირა."""
        assert s.pending and s.pending["kind"] == "intent"
        s.pending = None
        if not approve:
            s.log("intent_rejected")
            return await self.send(s, "[UI] მომხმარებელმა მიზანი არ დაადასტურა.")
        s.intent = self.guard.approve_intent(s.require_intent()["id"])
        s.log("intent_approved", intent_id=s.intent["id"])
        if s.intent_status == "awaiting_funds":  # PREAUTH_MODE=intent: hold მაქსიმალურ თანხაზე
            hold = self.guard.create_hold(s.intent["id"])
            s.log("hold", hold=hold)
            s.intent = self.guard.get_mandate(s.intent["id"])
            if s.intent_status == "funding_failed":
                return await self.send(s, "[UI] ბანკმა ბარათზე თანხის დაბლოკვა უარყო "
                                          f"({(hold.get('decline') or {}).get('code')}). აუხსენი მომხმარებელს.")
            if s.intent_status != "active":
                s.pending = {"kind": "funding", "hold": hold}
                return "ბარათის დასადასტურებლად გადადით ბანკის გვერდზე. დადასტურების შემდეგ გავაგრძელებ."
        return await self.send(s, f"[UI] მომხმარებელმა მიზანი დაადასტურა ({s.intent['id']}). გააგრძელე ძებნა.")

    async def funding_done(self, s: Session, _: bool = True) -> str:
        """UI: მომხმარებელი ბანკის გვერდიდან დაბრუნდა. ვამოწმებთ, hold დადასტურდა თუ არა."""
        assert s.pending and s.pending["kind"] == "funding"
        try:  # bank callback შეიძლება არ მოვიდეს: adapter-ს ვთხოვთ, ბანკს თვითონ ჰკითხოს სტატუსი
            self.guard.hold_status(s.require_intent()["id"])
        except Exception:  # noqa: BLE001 — Mandate-ის სტატუსი მაინც ქვემოთ მოწმდება
            pass
        s.intent = self.guard.get_mandate(s.require_intent()["id"])
        if s.intent_status == "active":
            s.pending = None
            return await self.send(s, "[UI] ბარათი დადასტურდა, თანხა დაბლოკილია. გააგრძელე ძებნა.")
        if s.intent_status == "awaiting_funds":
            return "ბანკს ჯერ არ დაუდასტურებია. სცადეთ ცოტა ხანში."
        s.pending = None
        return await self.send(s, f"[UI] ბარათი ვერ დადასტურდა (სტატუსი: {s.intent_status}). აუხსენი მომხმარებელს.")

    async def decide_payment(self, s: Session, approve: bool) -> str:
        """UI: Firewall-ის ask_human ბარათზე მომხმარებლის პასუხი → ახალი decision → adapter resume."""
        assert s.pending and s.pending["kind"] == "payment"
        p, s.pending = s.pending["payment"], None
        decision = self.guard.human_choice(p["decision"]["decision_id"], "approve" if approve else "reject")
        s.log("payment_human", decision_id=decision["decision_id"], approve=approve)
        s.payment = self.guard.resume_payment(p["payment_id"], decision["decision_id"])
        self._refresh_intent(s)
        if s.payment["status"] == "rejected_by_human":
            return await self.send(s, "[UI] მომხმარებელმა გადახდა უარყო. შესთავაზე სხვა ვარიანტი ან დაასრულე.")
        return await self.send(s, f"[UI] მომხმარებელმა გადახდა დაადასტურა. შედეგი: "
                                  f"{json.dumps(s.payment, ensure_ascii=False)}")

    # ---------- ციკლი ----------

    async def _run(self, s: Session) -> str:
        text = ""
        for _ in range(MAX_STEPS):
            resp = self.llm(system_prompt(self.today()), s.messages, self.tools)
            if resp.stop_reason == "refusal":
                return "ბოდიში, ამ თხოვნას ვერ შევასრულებ."
            s.messages.append({"role": "assistant", "content": resp.content})
            text = "".join(b.text for b in resp.content if b.type == "text")
            if resp.stop_reason == "pause_turn":
                continue
            calls = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use" or not calls:
                return text
            results = []
            for b in calls:
                try:
                    out, is_err = await self._exec(s, b.name, dict(b.input)), False
                except ToolError as e:
                    out, is_err = {"error": str(e)}, True
                s.log("tool", name=b.name, input=dict(b.input), output=out, error=is_err)
                results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": is_err,
                                "content": json.dumps(out, ensure_ascii=False)})
            s.messages.append({"role": "user", "content": results})
            if s.pending:  # ადამიანის დასტური საჭიროა: ციკლს ვაჩერებთ
                return text or PENDING_TEXT.get(s.pending["kind"], "")
        return text or "ნაბიჯების ლიმიტი ამოიწურა."

    # ---------- tool-ების შესრულება ----------

    async def _exec(self, s: Session, name: str, a: dict) -> Any:
        if name == "propose_intent":
            return self._propose_intent(s, a)
        if name == "request_refund":  # მიზანი უკვე „consumed"-ია, ამიტომ active-ის შემოწმებამდე
            return self._request_refund(s, a)
        if s.intent_status != "active":
            raise ToolError("ჯერ საჭიროა მომხმარებლის მიერ დადასტურებული მიზანი (propose_intent).")
        allowed = s.require_intent()["constraints"]["allowed_merchants"]
        if "merchant_id" in a and a["merchant_id"] not in allowed:
            raise ToolError(f"მაღაზია {a['merchant_id']} მიზანში დაშვებული არ არის.")
        if name == "search_products":
            args = {"query_ka": a["query_ka"], "size": a.get("size")}
            if a.get("max_price_gel") is not None:
                args["max_price_minor"] = round(a["max_price_gel"] * 100)
            items = await self.merchants.call(a["merchant_id"], "search_products", args)
            return [self._inspect(s, a["merchant_id"], "search_products", p) for p in items]
        if name == "get_product":
            p = await self.merchants.call(a["merchant_id"], "get_product", {"sku": a["sku"]})
            return self._inspect(s, a["merchant_id"], "get_product", p)
        if name == "create_quote":
            return await self._create_quote(s, a)
        if name == "request_cart_mandate":
            return self._request_cart(s, a["quote_id"])
        if name == "request_payment":
            return self._request_payment(s, a["cart_id"])
        raise ToolError(f"unknown tool {name}")

    def _propose_intent(self, s: Session, a: dict) -> dict:
        if s.intent_status in {"awaiting_funds", "active"}:
            raise ToolError("მიზანი უკვე დადასტურებულია.")
        hints = {"query_ka": a["query_ka"]}
        if a.get("size"):
            hints["size"] = a["size"]
        constraints = {
            "categories": [a["category"]], "item_hints": hints,
            "max_total": {"amount_minor": round(a["max_total_gel"] * 100), "currency": "GEL"},
            "max_items": a["max_items"], "allowed_merchants": self.merchants.ids,
        }
        if a.get("deliver_by"):
            constraints["deliver_by"] = f"{a['deliver_by']}T20:00:00Z"
        ship_to = {"recipient_ka": a.get("recipient_ka", "").strip(), "phone": a.get("phone", "").strip(),
                   "city": a.get("city", "").strip(), "address_ka": a.get("address_ka", "").strip()}
        missing = [k for k, v in ship_to.items() if not v]
        if missing:
            raise ToolError("მიწოდების მონაცემები აკლია: " + ", ".join(missing) + ". ჰკითხე მომხმარებელს, არ მოიგონო.")
        if sum(ch.isdigit() for ch in ship_to["phone"]) < 9:
            raise ToolError("ტელეფონის ნომერი არასრულია (მინიმუმ 9 ციფრი). ჰკითხე მომხმარებელს.")
        if a.get("delivery_note_ka"):
            ship_to["note_ka"] = a["delivery_note_ka"].strip()
        body = {"natural_language_ka": a["natural_language_ka"], "constraints": constraints, "ship_to": ship_to}
        if s.trace_id:
            body["trace_id"] = s.trace_id
        s.intent = self.guard.propose_intent(body)
        s.trace_id = s.intent["trace_id"]
        s.pending = {"kind": "intent", "intent": s.intent}
        return {"intent_id": s.intent["id"], "status": "pending_user",
                "note": "მომხმარებელი UI-ში ადასტურებს. შეჩერდი და დაელოდე."}

    def _inspect(self, s: Session, merchant_id: str, tool: str, product: dict) -> dict:
        text_fields = {k: v for k, v in product.items() if k.endswith("_ka") and isinstance(v, str)}
        res = self.guard.inspect({
            "trace_id": s.trace_id, "intent_id": s.require_intent()["id"],
            "source": {"kind": "mcp_tool_result", "merchant_id": merchant_id, "tool": tool, "ref": product.get("sku")},
            "content": text_fields,
        })
        # მაღაზიის სახელი რეესტრიდან (არა მაღაზიის ტექსტიდან), რომ აგენტმა მომხმარებელს სახელით უთხრას
        clean = {**product, **(res.get("sanitized_content") or {}), "merchant_name_ka": merchant_name(merchant_id)}
        key = (merchant_id, product["sku"])
        if res.get("verdict") == "blocked":
            s.blocked.add(key)
            clean["firewall"] = {"verdict": "blocked", "explanation_ka": res.get("explanation_ka", "")}
            s.log("firewall_blocked", merchant_id=merchant_id, sku=product["sku"], findings=res.get("findings", []),
                  explanation_ka=res.get("explanation_ka", ""))
        s.products[key] = clean
        return clean

    async def _create_quote(self, s: Session, a: dict) -> dict:
        key = (a["merchant_id"], a["sku"])
        if key in s.blocked:
            raise ToolError("ეს პროდუქტი Firewall-მა დაბლოკა და კალათაში ვერ მოხვდება.")
        if key not in s.products:
            raise ToolError("ჯერ ნახე პროდუქტი search_products ან get_product-ით.")
        item = {"sku": a["sku"], "quantity": a["quantity"]}
        if a.get("size"):
            item["size"] = a["size"]
        # ქალაქს ვიღებთ დადასტურებული მიზნიდან და არა LLM-ისგან
        city = s.require_intent()["ship_to"]["city"]
        q = await self.merchants.call(a["merchant_id"], "create_quote", {"items": [item], "city": city})
        s.quotes[q["quote_id"]] = q
        keys = ("quote_id", "merchant_id", "items", "shipping", "total", "delivery_eta", "expires_at")
        return {k: q[k] for k in keys}

    def _request_cart(self, s: Session, quote_id: str) -> dict:
        q = s.quotes.get(quote_id)
        if q is None:
            raise ToolError("უცნობი quote_id.")
        mid = q["merchant_id"]
        for it in q["items"]:
            if (mid, it["sku"]) not in s.products or (mid, it["sku"]) in s.blocked:
                raise ToolError(f"პროდუქტი {it['sku']} დაუშვებელია.")
        # Mandate service quote-ს თვითონ იღებს მაღაზიიდან; ჩვენ მხოლოდ id-ებს ვაგზავნით
        res = self.guard.create_cart(s.require_intent()["id"], mid, quote_id)
        if res["status"] == "signed":
            s.carts[res["cart_id"]] = res["cart"]
        return {"cart_id": res.get("cart_id"), "status": res["status"], "reasons": res.get("reasons", [])}

    def _refresh_intent(self, s: Session) -> None:
        """გადახდის შემდეგ მიზნის სტატუსი იცვლება (captured → consumed); UI-ს ახალი state სჭირდება."""
        if s.payment and s.payment.get("status") == "captured":
            s.intent = self.guard.get_mandate(s.require_intent()["id"])

    def _request_payment(self, s: Session, cart_id: str) -> dict:
        if cart_id not in s.carts:
            raise ToolError("კალათა ხელმოწერილი არ არის.")
        res = self.guard.pay(cart_id)  # adapter: Firewall /decide → Payment მანდატი → გადახდა
        decision = res.get("decision") or {}
        s.log("payment", status=res["status"], verdict=decision.get("verdict"))
        if res["status"] == "requires_human":
            s.pending = {"kind": "payment", "payment": res}
            return {"status": "requires_human", "explanation_ka": decision.get("explanation_ka"),
                    "note": "მომხმარებელი UI-ში ადასტურებს. შეჩერდი და დაელოდე."}
        if res["status"] == "captured":
            s.payment = res
            self._refresh_intent(s)
        return {"status": res["status"], "payment_id": res["payment_id"], "order_id": res.get("order_id"),
                "amount": res.get("amount"), "explanation_ka": decision.get("explanation_ka"),
                "decline": res.get("decline")}

    def _request_refund(self, s: Session, a: dict) -> dict:
        p = s.payment
        if not p or p.get("status") not in REFUNDABLE:
            raise ToolError("ამ საუბარში დასაბრუნებელი გადახდა არ არის.")
        captured = p["amount"]["amount_minor"]
        left = captured - (p.get("refunded_total") or {}).get("amount_minor", 0)
        amount = round(a["amount_gel"] * 100) if a.get("amount_gel") is not None else left
        # payment_id სესიიდან და არა LLM-ისგან: აგენტი სხვის გადახდას ვერ დააბრუნებს
        res = self.guard.refund(p["payment_id"], {"amount_minor": amount, "currency": p["amount"]["currency"]},
                                a["reason_code"])
        p["status"], p["refunded_total"] = res["status"], res["refunded_total"]
        s.log("refund", amount_minor=amount, status=res["status"], reason_code=a["reason_code"])
        return {"status": res["status"], "refunded": res["amount"], "refunded_total": res["refunded_total"],
                "note": "თანხა ბარათზე ბრუნდება ბანკის წესით (ჩვეულებრივ 1-3 სამუშაო დღე)."}
