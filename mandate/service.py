"""Mandate service-ის ლოგიკა v0.2: Intent/Cart/Payment-ის შექმნა, HMAC ხელმოწერა და შემოწმება.

v0.2-ის მთავარი წესები:
- Mandate service პოლიტიკას არ ამოწმებს (ბიუჯეტი, კატეგორია, რაოდენობა, ვადა). ეს მხოლოდ Firewall-შია.
  აქ მოწმდება მხოლოდ სტრუქტურა: Intent აქტიურია, quote არსებობს, ვადა არ გასვლია, hash ემთხვევა.
- quote-ს Mandate service თვითონ იღებს მაღაზიიდან (get_quote). აგენტი მხოლოდ quote_id-ს გადასცემს.
- Payment მანდატი იქმნება მხოლოდ Firewall-ის ხელმოწერილი `allow`-ით, რომლის subject ამ კალათას
  ემთხვევა და რომელიც ჯერ გამოყენებული არ არის.
- ჰეში და ხელმოწერა არ ფარავს `signature` და `state` ველებს; სტატუსი `state`-შია.
- Intent იხარჯება (consumed) მხოლოდ რეალური გადახდის შემდეგ (outcome=captured). decline-ის შემდეგ
  Intent აქტიური რჩება და შეიძლება სხვა კალათის არჩევა.
"""
from datetime import datetime, timedelta
from typing import Literal

from common.clock import Clock, utcnow
from common.config import PreauthMode
from common.crypto import hmac_sign, hmac_verify, sha256_hash, signed_part
from common.errors import ServiceError
from common.ids import new_id
from common.merchants import JURY_CHECKOUT_MESSAGE, MERCHANTS, checkout_allowed, merchant_checkout, merchant_name
from common.models import Money

from .models import (
    CART_TERMINAL, INTENT_TERMINAL, ON_DELIVERY, PAYMENT_TERMINAL, ApprovalMethod, ApprovedBy, CartItem, CartMandate,
    CartRequest, CartResult, Discount, Funding, IntentMandate, MerchantRef, Payee, PaymentFunding, PaymentMandate,
    PaymentRequest, ProposeIntentRequest, Quote, QuoteRef, Reason, Shipping, ShipTo, VerifyReason, VerifyResult,
)
from .ports import DecisionVerifier, QuoteSource, Unavailable
from .store import MemoryStore

CART_TTL = timedelta(minutes=15)
PAYMENT_TTL = timedelta(minutes=12)
TYPES = {"im": "intent_mandate", "cm": "cart_mandate", "pm": "payment_mandate"}


def _parse_dt(value) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _err(code: str, ka: str, en: str, status: int = 409, **kw) -> ServiceError:
    return ServiceError(code, ka, en, status=status, **kw)


def hold_amount_minor(max_total_minor: int, pct: int) -> int:
    """max_total × (1 + pct/100), მთელ თეთრებში, ზემოთ დამრგვალებით."""
    return -(-max_total_minor * (100 + pct) // 100)


_PROVIDER: dict[str, Literal["courier", "merchant_checkout"]] = {
    "on_delivery": "courier", "merchant_checkout": "merchant_checkout"}


class MandateService:
    def __init__(self, kid: str, key: bytes, quotes: QuoteSource, decisions: DecisionVerifier, *,
                 preauth_mode: PreauthMode = "intent", store: MemoryStore | None = None, clock: Clock = utcnow):
        self.kid, self._key = kid, key
        self.quotes, self.decisions = quotes, decisions
        self.preauth_mode = preauth_mode
        self.store = store or MemoryStore()
        self.now = clock

    # ---------- დამხმარე ----------

    def _sign(self, model) -> dict:
        doc = model.model_dump(mode="json", exclude={"signature", "state"})
        doc["signature"] = hmac_sign(doc, self._key, self.kid)
        return doc

    def _state(self, status: str, **extra) -> dict:
        return {"status": status, **extra, "updated_at": self.now().strftime("%Y-%m-%dT%H:%M:%SZ")}

    def _set_status(self, mandate_id: str, status: str, **extra) -> None:
        old = self.store.states[mandate_id]
        self.store.states[mandate_id] = {**old, **extra, **self._state(status)}

    def _refresh(self, mandate_id: str) -> None:
        """ვადაგასული არატერმინალური მანდატი → expired."""
        doc, st = self.store.get(mandate_id), self.store.states.get(mandate_id)
        if doc is None or st is None:
            return
        terminal = {"intent_mandate": INTENT_TERMINAL, "cart_mandate": CART_TERMINAL,
                    "payment_mandate": PAYMENT_TERMINAL}[doc["type"]]
        if st["status"] not in terminal and _parse_dt(doc["expires_at"]) <= self.now():
            self._set_status(mandate_id, "expired")

    def _doc(self, mandate_id: str, mtype: str | None = None) -> dict:
        doc = self.store.get(mandate_id)
        if doc is None or (mtype and doc["type"] != mtype):
            raise _err("NOT_FOUND", "მანდატი ვერ მოიძებნა", f"{mtype or 'mandate'} {mandate_id} not found", 404)
        self._refresh(mandate_id)
        return doc

    def status(self, mandate_id: str) -> str:
        return self.store.states[mandate_id]["status"]

    def get(self, mandate_id: str) -> dict:
        with self.store.lock:
            doc = self._doc(mandate_id)
            return {**doc, "state": dict(self.store.states[mandate_id])}

    # ---------- Intent ----------

    def propose_intent(self, req: ProposeIntentRequest) -> dict:
        now = self.now()
        c, p = req.constraints, req.hitl_policy
        unknown = [m for m in c.allowed_merchants if m not in MERCHANTS]
        if unknown:  # მომხმარებლის დამატებული, ჯერ ინტეგრაციის გარეშე მაღაზია მანდატში ვერ მოხვდება
            raise _err("MERCHANT_UNKNOWN", f"მაღაზიასთან ინტეგრაცია არ გვაქვს: {', '.join(unknown)}",
                       f"Unknown merchant(s): {', '.join(unknown)}", status=422, trace_id=req.trace_id)
        if any(not checkout_allowed(m) for m in c.allowed_merchants):
            raise _err("COMPARISON_ONLY", JURY_CHECKOUT_MESSAGE, "Merchant is comparison-only", 403,
                       trace_id=req.trace_id)
        if c.payment_method in ON_DELIVERY:  # კურიერთან: ბარათზე არაფერი იბლოკება
            funding = Funding(mode="on_delivery")
        elif all(merchant_checkout(m) == "merchant" for m in c.allowed_merchants):
            funding = Funding(mode="merchant_checkout")  # ბარათს მაღაზიის ბანკი ჭრის: ჩვენი hold ზედმეტია
        elif self.preauth_mode == "intent":
            funding = Funding(mode="preauth_hold", hold_amount=Money(
                amount_minor=hold_amount_minor(c.max_total.amount_minor, p.over_budget_ask_up_to_pct),
                currency=c.max_total.currency))
        else:
            funding = Funding(mode="pay_on_cart")
        intent = IntentMandate(
            id=new_id("im"), trace_id=req.trace_id or new_id("tr"), user_id=req.user_id,
            natural_language_ka=req.natural_language_ka, constraints=c, ship_to=req.ship_to, hitl_policy=p,
            funding=funding,
            human_present_at_purchase=self.preauth_mode == "cart", created_at=now,
            expires_at=now + timedelta(hours=req.ttl_hours),
        )
        doc = intent.model_dump(mode="json", exclude={"state"})
        with self.store.lock:
            self.store.put(doc, self._state("pending_user"))
            return self.get(intent.id)

    def approve_intent(self, intent_id: str, method: ApprovalMethod = "ui_click") -> dict:
        """ადამიანის დასტური → ხელმოწერა. preauth_hold → awaiting_funds (hold-ის მოლოდინი), დანარჩენი → active
        (cart რეჟიმი და გადახდა კურიერთან)."""
        with self.store.lock:
            doc = self._doc(intent_id, "intent_mandate")
            if self.status(intent_id) != "pending_user":
                raise _err("INTENT_NOT_PENDING", "ეს მიზანი უკვე დადასტურებული, გაუქმებული ან ვადაგასულია",
                           "Intent is not pending approval", trace_id=doc["trace_id"])
            intent = IntentMandate.model_validate(doc)
            intent.approved_by = ApprovedBy(method=method, at=self.now())
            signed = self._sign(intent)
            needs_hold = intent.funding.mode == "preauth_hold"
            next_status = "awaiting_funds" if needs_hold else "active"
            self.store.put(signed, self._state(next_status))
            return self.get(intent_id)

    def set_funding(self, intent_id: str, status: str, hold_id: str) -> dict:
        """adapter-ის შეტყობინება hold-ზე: held → active, failed → funding_failed."""
        with self.store.lock:
            doc = self._doc(intent_id, "intent_mandate")
            if self.status(intent_id) != "awaiting_funds":
                raise _err("INTENT_NOT_AWAITING_FUNDS", "ეს მიზანი დაფინანსებას არ ელოდება",
                           f"Intent state is {self.status(intent_id)}", trace_id=doc["trace_id"])
            self._set_status(intent_id, "active" if status == "held" else "funding_failed", hold_id=hold_id)
            return self.get(intent_id)

    def revoke(self, mandate_id: str) -> dict:
        """მომხმარებელი აუქმებს. Intent → revoked (adapter ათავისუფლებს hold-ს), Cart → abandoned."""
        with self.store.lock:
            doc = self._doc(mandate_id)
            st = self.status(mandate_id)
            if doc["type"] == "intent_mandate" and st not in INTENT_TERMINAL:
                self._set_status(mandate_id, "revoked")
            elif doc["type"] == "cart_mandate" and st not in CART_TERMINAL:
                self._set_status(mandate_id, "abandoned")
            elif doc["type"] == "payment_mandate" or st in INTENT_TERMINAL | CART_TERMINAL:
                raise _err("NOT_REVOCABLE", "ამ მანდატის გაუქმება აღარ შეიძლება",
                           f"{doc['type']} in state {st} cannot be revoked", trace_id=doc["trace_id"])
            return self.get(mandate_id)

    # ---------- Cart ----------

    def _fetch_quote(self, req: CartRequest, trace_id: str, ship_city: str) -> tuple[Quote | None, list[Reason]]:
        def rej(code: str, ka: str) -> tuple[None, list[Reason]]:
            return None, [Reason(code=code, detail_ka=ka)]

        try:
            raw = self.quotes.get_quote(req.merchant_id, req.quote_id)
        except Unavailable as exc:
            raise _err("MERCHANT_UNAVAILABLE", "მაღაზია არ პასუხობს, სცადეთ ცოტა ხანში",
                       f"merchant did not answer: {exc}", 503, retryable=True, trace_id=trace_id) from exc
        if raw is None:
            return rej("QUOTE_NOT_FOUND", f"მაღაზიამ შეთავაზება {req.quote_id} ვერ იპოვა.")
        try:
            quote = Quote.model_validate(raw)
        except ValueError:
            return rej("QUOTE_INVALID", "მაღაზიის შეთავაზების ფორმატი არასწორია.")
        if quote.quote_hash != sha256_hash({k: v for k, v in raw.items() if k != "quote_hash"}):
            return rej("QUOTE_HASH_MISMATCH", "შეთავაზების ჰეში არ ემთხვევა მის შინაარსს.")
        if quote.merchant_id != req.merchant_id or quote.quote_id != req.quote_id:
            return rej("MERCHANT_MISMATCH", f"შეთავაზება მაღაზია {quote.merchant_id}-ისაა, არა {req.merchant_id}-ის.")
        if quote.expires_at <= self.now():
            return rej("QUOTE_EXPIRED", "მაღაზიის შეთავაზებას ვადა გაუვიდა.")
        if quote.shipping.city.strip() != ship_city.strip():
            return rej("SHIP_CITY_MISMATCH",
                       f"შეთავაზება ქალაქ „{quote.shipping.city}“-შია, მისამართი კი „{ship_city}“-ში.")
        currencies = {quote.total.currency, quote.shipping.amount.currency}
        currencies |= {i.unit_price.currency for i in quote.items} | {d.amount.currency for d in quote.discounts}
        computed = sum(i.unit_price.amount_minor * i.quantity for i in quote.items)
        computed += quote.shipping.amount.amount_minor
        computed -= sum(d.amount.amount_minor for d in quote.discounts)  # აქციის ხაზები მაღაზიის quote-იდან
        if len(currencies) != 1 or computed != quote.total.amount_minor:
            return rej("QUOTE_TOTAL_MISMATCH", "შეთავაზების ჯამი ნივთებისა და მიწოდების ჯამს არ ემთხვევა.")
        return quote, []

    def _replaceable(self, req: CartRequest) -> list[Reason]:
        """replaces_cart_id: ძველი კალათა იმავე intent-ისაა და ჯერ არ არის გადახდილი (lock-ის ქვეშ)."""
        if not req.replaces_cart_id:
            return []
        old = self.store.get(req.replaces_cart_id)
        if old is None or old["type"] != "cart_mandate" or old["intent_id"] != req.intent_id:
            return [Reason(code="REPLACED_CART_INVALID",
                           detail_ka="ჩასანაცვლებელი კალათა ამ მიზანს არ ეკუთვნის ან არ არსებობს.")]
        self._refresh(old["id"])
        pm_id = self.store.payment_by_cart.get(old["id"])
        if self.status(old["id"]) == "paid" or (pm_id and self.status(pm_id) == "issued"):
            return [Reason(code="REPLACED_CART_PAID",
                           detail_ka="ძველი კალათა უკვე გადახდილია ან გადახდა მიმდინარეობს.")]
        return []

    def create_cart(self, req: CartRequest) -> CartResult:
        with self.store.lock:
            intent = self._doc(req.intent_id, "intent_mandate")
            tid = intent["trace_id"]
            if not checkout_allowed(req.merchant_id):
                return CartResult(status="rejected", reasons=[Reason(
                    code="COMPARISON_ONLY", detail_ka=JURY_CHECKOUT_MESSAGE)])
            st = self.status(req.intent_id)
            if st != "active":
                return CartResult(status="rejected", reasons=[Reason(
                    code="INTENT_NOT_ACTIVE", detail_ka=f"მიზანი არ არის აქტიური (სტატუსი: {st}).")])
            bad = self._replaceable(req)
            if bad:
                return CartResult(status="rejected", reasons=bad)
        # მაღაზიის ზარი lock-ის გარეთ: 3 წამამდე შეიძლება გაგრძელდეს
        quote, reasons = self._fetch_quote(req, tid, intent["ship_to"]["city"])
        if quote is None:
            return CartResult(status="rejected", reasons=reasons)
        with self.store.lock:
            if self.status(req.intent_id) != "active":  # ზარის დროს შეიძლება გაუქმდა
                return CartResult(status="rejected", reasons=[Reason(
                    code="INTENT_NOT_ACTIVE", detail_ka="მიზანი აღარ არის აქტიური.")])
            bad = self._replaceable(req)
            if bad:
                return CartResult(status="rejected", reasons=bad)
            now = self.now()
            cart = CartMandate(
                id=new_id("cm"), trace_id=tid, intent_id=intent["id"], intent_hash=sha256_hash(intent),
                merchant=MerchantRef(id=quote.merchant_id, name_ka=merchant_name(quote.merchant_id)),
                quote=QuoteRef(quote_id=quote.quote_id, quote_hash=quote.quote_hash, expires_at=quote.expires_at),
                items=[CartItem(sku=i.sku, title_ka=i.title_ka, category=i.category,
                                attributes={"size": i.size} if i.size else {}, quantity=i.quantity,
                                unit_price=i.unit_price) for i in quote.items],
                shipping=Shipping(amount=quote.shipping.amount, delivery_eta=quote.delivery_eta,
                                  city=quote.shipping.city, address=ShipTo.model_validate(intent["ship_to"])),
                discounts=[Discount.model_validate(d.model_dump()) for d in quote.discounts],
                total=quote.total, replaces_cart_id=req.replaces_cart_id, created_at=now,
                expires_at=min(now + CART_TTL, quote.expires_at, _parse_dt(intent["expires_at"])),
            )
            signed = self._sign(cart)
            self.store.put(signed, self._state("signed"))
            if req.replaces_cart_id and self.status(req.replaces_cart_id) == "signed":
                self._set_status(req.replaces_cart_id, "abandoned")  # ძველი ფასით აღარ გადავიხდით
            return CartResult(status="signed", cart_id=cart.id, cart=self.get(cart.id))

    # ---------- Payment ----------

    def create_payment(self, req: PaymentRequest) -> dict:
        with self.store.lock:
            cart = self._doc(req.cart_id, "cart_mandate")
            tid = cart["trace_id"]
            if not checkout_allowed(cart["merchant"]["id"]):
                raise _err("COMPARISON_ONLY", JURY_CHECKOUT_MESSAGE, "Merchant is comparison-only", 403,
                           trace_id=tid)
            existing = self.store.payment_by_cart.get(req.cart_id)
            if existing:
                if self.store.docs[existing]["firewall_decision_id"] == req.decision_id:  # idempotent გამეორება
                    return self.get(existing)
                raise _err("DUPLICATE_PAYMENT", "ამ კალათისთვის გადახდა უკვე შექმნილია",
                           "Payment mandate already exists for this cart", trace_id=tid,
                           details={"payment_mandate_id": existing})
            if self.status(req.cart_id) != "signed":
                raise _err("CART_NOT_SIGNED", "კალათა გადახდისთვის მზად არ არის",
                           f"Cart state is {self.status(req.cart_id)}", trace_id=tid)
            intent = self._doc(cart["intent_id"], "intent_mandate")
            if self.status(intent["id"]) != "active":
                raise _err("INTENT_NOT_ACTIVE", "მიზანი არ არის აქტიური",
                           f"Intent state is {self.status(intent['id'])}", trace_id=tid)
            in_flight = [pm_id for pm_id in self.store.payment_by_cart.values()
                         if self.store.docs[pm_id]["intent_id"] == intent["id"] and self.status(pm_id) == "issued"]
            if in_flight:
                raise _err("PAYMENT_IN_PROGRESS", "ამ მიზნით სხვა გადახდა უკვე მიმდინარეობს",
                           "Another payment for this intent is in progress", trace_id=tid,
                           details={"payment_mandate_id": in_flight[0]})
            problems = self._chain(cart)
            if problems:
                raise _err("CHAIN_MISMATCH", "მანდატების ჯაჭვი არ ემთხვევა", "Mandate chain invalid", trace_id=tid,
                           details={"reasons": [p.model_dump() for p in problems]})

        # Firewall-ის ზარი lock-ის გარეთ. ჩავარდნისას fail-closed.
        try:
            d = self.decisions.verify(req.decision_id)
        except Unavailable as exc:
            raise _err("FIREWALL_UNAVAILABLE", "Firewall არ პასუხობს, გადახდა შეჩერებულია",
                       f"firewall did not answer: {exc}", 503, retryable=True, trace_id=tid) from exc

        def deny(code: str, ka: str, en: str) -> ServiceError:
            return _err(code, ka, en, 403, trace_id=tid, details={"decision_id": req.decision_id})

        if not d.valid or d.decision_id != req.decision_id or d.subject is None:
            raise deny("DECISION_INVALID", "Firewall-ის გადაწყვეტილება ვერ დადასტურდა", "Decision signature invalid")
        if d.verdict != "allow":
            raise deny("DECISION_NOT_ALLOW", "Firewall-მა გადახდა არ დაუშვა", f"Decision verdict is {d.verdict}")
        if d.expires_at is None or d.expires_at <= self.now():
            raise deny("DECISION_EXPIRED", "Firewall-ის გადაწყვეტილებას ვადა გაუვიდა", "Decision expired")
        s = d.subject
        expected = {"action": "pay", "intent_id": cart["intent_id"], "cart_id": cart["id"],
                    "cart_hash": sha256_hash(cart), "merchant_id": cart["merchant"]["id"], "amount": cart["total"]}
        got = s.model_dump(mode="json")
        if got != expected:
            diff = sorted(k for k in expected if got.get(k) != expected[k])
            raise _err("DECISION_SUBJECT_MISMATCH", "Firewall-ის გადაწყვეტილება სხვა კალათას ან თანხას ეხება",
                       f"Decision subject differs: {diff}", 403, trace_id=tid,
                       details={"decision_id": req.decision_id, "fields": diff})

        with self.store.lock:
            if req.decision_id in self.store.used_decisions:
                raise deny("DECISION_ALREADY_USED", "ეს გადაწყვეტილება უკვე გამოყენებულია", "Decision already used")
            if req.cart_id in self.store.payment_by_cart or self.status(req.cart_id) != "signed" \
                    or self.status(intent["id"]) != "active":
                raise _err("STATE_CHANGED", "მდგომარეობა შეიცვალა, სცადეთ თავიდან", "State changed during checks",
                           trace_id=tid, retryable=True)
            now = self.now()
            hold_id = self.store.states[intent["id"]].get("hold_id")
            pm = PaymentMandate(
                id=new_id("pm"), trace_id=tid, intent_id=intent["id"], cart_id=cart["id"],
                cart_hash=sha256_hash(cart),
                payee=Payee(merchant_id=cart["merchant"]["id"], name_ka=cart["merchant"]["name_ka"]),
                amount=cart["total"],
                funding=PaymentFunding(mode=intent["funding"]["mode"], hold_id=hold_id,
                                       provider=_PROVIDER.get(intent["funding"]["mode"], "tbc_checkout")),
                firewall_decision_id=req.decision_id, human_approval_id=d.human_approval_id,
                created_at=now, expires_at=min(now + PAYMENT_TTL, _parse_dt(cart["expires_at"])),
            )
            signed = self._sign(pm)
            self.store.put(signed, self._state("issued"))
            self.store.payment_by_cart[cart["id"]] = pm.id
            self.store.used_decisions[req.decision_id] = pm.id
            return self.get(pm.id)

    def payment_outcome(self, pm_id: str, status: str) -> dict:
        """adapter-ის შეტყობინება: captured → Payment used, Cart paid, Intent consumed.
        pay_on_delivery (მხოლოდ on_delivery მიზანზე) → Payment used, Cart ordered, Intent consumed.
        failed / expired → Payment used/expired, Cart abandoned, Intent აქტიური რჩება (შეიძლება სხვა კალათა)."""
        with self.store.lock:
            pm = self._doc(pm_id, "payment_mandate")
            if self.status(pm_id) != "issued" and not (status == "expired" and self.status(pm_id) == "expired"):
                raise _err("PAYMENT_NOT_ISSUED", "ამ გადახდის შედეგი უკვე ჩაწერილია",
                           f"Payment state is {self.status(pm_id)}", trace_id=pm["trace_id"])
            if status in ("captured", "pay_on_delivery"):
                if (status == "pay_on_delivery") != (pm["funding"]["mode"] == "on_delivery"):
                    raise _err("OUTCOME_MODE_MISMATCH", "გადახდის შედეგი გადახდის გზას არ ემთხვევა",
                               f"outcome {status} for funding {pm['funding']['mode']}", trace_id=pm["trace_id"])
                self._set_status(pm_id, "used")
                self._set_status(pm["cart_id"], "paid" if status == "captured" else "ordered")
                self._set_status(pm["intent_id"], "consumed")
            else:
                self._set_status(pm_id, "used" if status == "failed" else "expired")
                if self.status(pm["cart_id"]) == "signed":
                    self._set_status(pm["cart_id"], "abandoned")
            return self.get(pm_id)

    # ---------- შემოწმება ----------

    def _chain(self, doc: dict) -> list[VerifyReason]:
        """მშობელ მანდატებთან კავშირი საცავის მიხედვით (ჰეში, id, trace, თანხა, მიმღები)."""
        out: list[VerifyReason] = []

        def bad(detail: str) -> None:
            out.append(VerifyReason(code="CHAIN_MISMATCH", mandate_id=doc.get("id"), detail=detail))

        try:
            if doc["type"] == "cart_mandate":
                intent = self.store.get(doc["intent_id"])
                if intent is None or intent["type"] != "intent_mandate":
                    return [VerifyReason(code="CHAIN_MISMATCH", mandate_id=doc["id"], detail="intent not found")]
                if not hmac_verify(intent, {self.kid: self._key}):
                    bad("intent signature invalid")
                if doc["intent_hash"] != sha256_hash(intent):
                    bad("cart.intent_hash != sha256(intent)")
                if doc["trace_id"] != intent["trace_id"]:
                    bad("trace_id differs")
            elif doc["type"] == "payment_mandate":
                cart = self.store.get(doc["cart_id"])
                if cart is None or cart["type"] != "cart_mandate":
                    return [VerifyReason(code="CHAIN_MISMATCH", mandate_id=doc["id"], detail="cart not found")]
                if not hmac_verify(cart, {self.kid: self._key}):
                    bad("cart signature invalid")
                if doc["cart_hash"] != sha256_hash(cart):
                    bad("payment.cart_hash != sha256(cart)")
                if doc["intent_id"] != cart["intent_id"]:
                    bad("payment.intent_id != cart.intent_id")
                if doc["amount"] != cart["total"]:
                    bad("payment.amount != cart.total")
                if doc["payee"]["merchant_id"] != cart["merchant"]["id"]:
                    bad("payee != cart.merchant")
                if doc["trace_id"] != cart["trace_id"]:
                    bad("trace_id differs")
                out += self._chain(cart)
        except (KeyError, TypeError) as exc:
            bad(f"malformed mandate: {exc}")
        return out

    def verify(self, doc: dict) -> VerifyResult:
        """ხელმოწერა (მხოლოდ ჩვენი გასაღებით), ვადა, ჯაჭვი და მიმდინარე სტატუსი."""
        if not isinstance(doc, dict) or doc.get("type") not in TYPES.values():
            return VerifyResult(valid=False, chain_ok=False, reasons=[
                VerifyReason(code="UNKNOWN_TYPE", mandate_id=doc.get("id") if isinstance(doc, dict) else None,
                             detail="not a mandate")])
        mid = doc.get("id")
        reasons: list[VerifyReason] = []
        if not hmac_verify(doc, {self.kid: self._key}):
            reasons.append(VerifyReason(code="MANDATE_SIGNATURE_INVALID", mandate_id=mid, detail="bad or missing HMAC"))
        with self.store.lock:
            stored = self.store.get(mid) if isinstance(mid, str) else None
            if not isinstance(mid, str) or stored is None:
                reasons.append(VerifyReason(code="MANDATE_UNKNOWN", mandate_id=mid,
                                            detail="not issued by this service"))
                status = None
            else:
                self._refresh(mid)
                status = self.status(mid)
                if signed_part(stored) != signed_part(doc):
                    reasons.append(VerifyReason(code="MANDATE_SIGNATURE_INVALID", mandate_id=mid,
                                                detail="differs from issued mandate"))
            try:
                if _parse_dt(doc["expires_at"]) <= self.now():
                    reasons.append(VerifyReason(code="MANDATE_EXPIRED", mandate_id=mid, detail=doc["expires_at"]))
            except (KeyError, ValueError, TypeError):
                reasons.append(VerifyReason(code="MANDATE_EXPIRED", mandate_id=mid, detail="missing expires_at"))
            if status == "revoked":
                reasons.append(VerifyReason(code="MANDATE_REVOKED", mandate_id=mid, detail="revoked by user"))
            chain = self._chain(doc)
        valid = not any(r.code in {"MANDATE_SIGNATURE_INVALID", "MANDATE_UNKNOWN", "MANDATE_EXPIRED",
                                   "MANDATE_REVOKED"} for r in reasons)
        return VerifyResult(valid=valid, chain_ok=not chain, status=status, reasons=reasons + chain)
