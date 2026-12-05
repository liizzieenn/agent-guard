"""Shopping Agent: საკუთარი tool-use ციკლი Claude Messages API-ზე (ფრეიმვორკის გარეშე).

უსაფრთხოების დიზაინი:
- LLM ფასებს და კალათას თვითონ ვერ „წერს": quote მაღაზიიდან მოდის და იხსნება მხოლოდ quote_id-ით,
  კალათის მანდატს Mandate service ქმნის intent-ის შეზღუდვებით.
- მაღაზიის ყოველი პასუხი ჯერ Firewall-ის /firewall/inspect-ზე გადის; LLM მხოლოდ sanitized ტექსტს ხედავს,
  დაბლოკილი SKU-ები კი create_quote-ზე უარყოფილია.
- ადამიანის დასტური (intent / needs_human კალათა / ask_human გადახდა) ციკლს აჩერებს; UI აგრძელებს.
"""
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from .clients import Guard, Merchants, ToolError
from .prompts import SYSTEM_KA

MAX_STEPS = 20
MODEL = os.getenv("AGENT_MODEL", "claude-opus-5-5")

LLM = Callable[[str, list, list], Any]  # (system, messages, tools) -> Message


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
             "deliver_by": {"type": "string", "description": "YYYY-MM-DD ან ცარიელი"}},
             "required": ["natural_language_ka", "category", "query_ka", "max_total_gel", "max_items"]}},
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
    pending: dict | None = None      # {"kind": "intent"|"cart"|"payment", ...} UI-სთვის
    events: list[dict] = field(default_factory=list)  # ჟურნალი UI-სთვის

    def log(self, kind: str, **data) -> None:
        self.events.append({"kind": kind, **data})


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
        assert s.pending and s.pending["kind"] == "intent"
        s.pending = None
        if not approve:
            s.log("intent_rejected")
            return await self.send(s, "[UI] მომხმარებელმა მიზანი არ დაადასტურა.")
        s.intent = self.guard.approve_intent(s.intent["id"])
        s.log("intent_approved", intent_id=s.intent["id"])
        return await self.send(s, f"[UI] მომხმარებელმა მიზანი დაადასტურა ({s.intent['id']}). გააგრძელე ძებნა.")

    async def decide_cart(self, s: Session, approve: bool) -> str:
        assert s.pending and s.pending["kind"] == "cart"
        cart_id = s.pending["cart_id"]
        s.pending = None
        res = self.guard.decide_cart(cart_id, "approve" if approve else "reject")
        if res["status"] == "signed":
            s.carts[cart_id] = res["cart"]
        s.log("cart_human", cart_id=cart_id, approve=approve)
        verdict = "დაადასტურა" if approve else "უარყო"
        return await self.send(s, f"[UI] მომხმარებელმა კალათა {cart_id} {verdict}.")

    async def decide_payment(self, s: Session, approve: bool) -> str:
        """Firewall-ის ask_human გადაწყვეტილებაზე მომხმარებლის პასუხი."""
        assert s.pending and s.pending["kind"] == "payment"
        p, s.pending = s.pending, None
        decision_id = p["decision"]["decision_id"]
        self.guard.human_choice(decision_id, "approve" if approve else "reject")
        s.log("payment_human", decision_id=decision_id, approve=approve)
        if not approve:
            return await self.send(s, "[UI] მომხმარებელმა გადახდა უარყო.")
        pm = self.guard.create_payment_mandate(p["cart_id"], decision_id)
        s.payment = self.guard.pay(pm)
        return await self.send(s, f"[UI] მომხმარებელმა გადახდა დაადასტურა. შედეგი: "
                                  f"{json.dumps(s.payment, ensure_ascii=False)}")

    # ---------- ციკლი ----------

    async def _run(self, s: Session) -> str:
        text = ""
        for _ in range(MAX_STEPS):
            resp = self.llm(SYSTEM_KA, s.messages, self.tools)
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
                return text
        return text or "ნაბიჯების ლიმიტი ამოიწურა."

    # ---------- tool-ების შესრულება ----------

    async def _exec(self, s: Session, name: str, a: dict) -> Any:
        if name == "propose_intent":
            return self._propose_intent(s, a)
        if s.intent is None or s.intent.get("status") != "active":
            raise ToolError("ჯერ საჭიროა მომხმარებლის მიერ დადასტურებული მიზანი (propose_intent).")
        allowed = s.intent["constraints"]["allowed_merchants"]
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
        if s.intent and s.intent.get("status") == "active":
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
        body = {"natural_language_ka": a["natural_language_ka"], "constraints": constraints}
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
            "trace_id": s.trace_id, "intent_id": s.intent["id"],
            "source": {"kind": "mcp_tool_result", "merchant_id": merchant_id, "tool": tool, "ref": product.get("sku")},
            "content": text_fields,
        })
        clean = {**product, **(res.get("sanitized_content") or {})}
        key = (merchant_id, product["sku"])
        if res.get("verdict") == "blocked":
            s.blocked.add(key)
            clean["firewall"] = {"verdict": "blocked", "explanation_ka": res.get("explanation_ka", "")}
            s.log("firewall_blocked", merchant_id=merchant_id, sku=product["sku"], findings=res.get("findings", []))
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
        q = await self.merchants.call(a["merchant_id"], "create_quote", {"items": [item]})
        s.quotes[q["quote_id"]] = q
        return {k: q[k] for k in ("quote_id", "merchant_id", "items", "shipping", "total", "delivery_eta", "expires_at")}

    def _request_cart(self, s: Session, quote_id: str) -> dict:
        q = s.quotes.get(quote_id)
        if q is None:
            raise ToolError("უცნობი quote_id.")
        mid = q["merchant_id"]
        products = []
        for it in q["items"]:
            p = s.products.get((mid, it["sku"]))
            if p is None or (mid, it["sku"]) in s.blocked:
                raise ToolError(f"პროდუქტი {it['sku']} დაუშვებელია.")
            products.append({"sku": p["sku"], "title_ka": p["title_ka"], "category": p["category"]})
        res = self.guard.create_cart({
            "intent_id": s.intent["id"], "merchant": {"id": mid, "name_ka": self.merchants.names.get(mid, mid)},
            "quote": q, "products": products,
        })
        if res["status"] == "signed":
            s.carts[res["cart_id"]] = res["cart"]
        elif res["status"] == "needs_human":
            s.pending = {"kind": "cart", "cart_id": res["cart_id"], "cart": res["cart"], "reasons": res["reasons"]}
        return {"cart_id": res.get("cart_id"), "status": res["status"], "reasons": res.get("reasons", [])}

    def _request_payment(self, s: Session, cart_id: str) -> dict:
        cart = s.carts.get(cart_id)
        if cart is None:
            raise ToolError("კალათა ხელმოწერილი არ არის.")
        q = s.quotes.get(cart["quote"]["quote_id"], {})
        decision = self.guard.decide({
            "trace_id": s.trace_id, "action": "pay", "intent_mandate": s.intent, "cart_mandate": cart,
            "fresh_quote": {"quote_id": q.get("quote_id"), "total": q.get("total")},
            "history": {"payment_attempts_10m": 0, "declines_for_cart": 0,
                        "blocked_skus": sorted(sku for _, sku in s.blocked)},
        })
        s.log("firewall_decision", verdict=decision["verdict"], reasons=decision.get("reasons", []))
        if decision["verdict"] == "block":
            return {"status": "blocked", "explanation_ka": decision.get("explanation_ka"), "reasons": decision.get("reasons")}
        if decision["verdict"] == "ask_human":
            s.pending = {"kind": "payment", "cart_id": cart_id, "decision": decision}
            return {"status": "ask_human", "explanation_ka": decision.get("explanation_ka")}
        pm = self.guard.create_payment_mandate(cart_id, decision["decision_id"])
        s.payment = self.guard.pay(pm)
        return {"status": "paid", "payment": s.payment, "payment_mandate_id": pm["id"]}
