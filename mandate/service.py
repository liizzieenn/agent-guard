"""Mandate service-ის ლოგიკა: Intent/Cart/Payment-ის შექმნა, HMAC ხელმოწერა და შემოწმება.

უსაფრთხოების მთავარი იდეები:
- Intent-ს ხელს ვაწერთ მხოლოდ მომხმარებლის დასტურის შემდეგ (approve).
- Cart იქმნება მხოლოდ Intent-ის შეზღუდვების ფარგლებში; ლიმიტის მცირე გადაჭარბება → needs_human.
- Payment იქმნება მხოლოდ ხელმოწერილი Cart-ისთვის და Firewall-ის გადაწყვეტილების ID-ით.
- ერთ Intent-ზე მხოლოდ ერთი გადახდა (consumed), ერთ Cart-ზე მხოლოდ ერთი Payment mandate.
- ჯაჭვი მიბმულია ჰეშებით: cart.intent_hash = sha256(intent), payment.cart_hash = sha256(cart).
"""
from datetime import datetime, timedelta

from common.clock import Clock, utcnow
from common.crypto import hmac_sign, hmac_verify, sha256_hash
from common.errors import ServiceError
from common.ids import new_id

from .models import (
    ApprovedBy, CartItem, CartMandate, CartRequest, CartResult, HitlPolicy, IntentMandate, Payee,
    PaymentMandate, PaymentRequest, ProposeIntentRequest, QuoteRef, Reason, Shipping, VerifyError,
    VerifyResult,
)
from .store import MemoryStore

PAYMENT_TTL = timedelta(minutes=12)


def _gel(minor: int) -> str:
    return f"{minor / 100:.2f}".rstrip("0").rstrip(".") + "₾"


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _err(code: str, ka: str, en: str, status: int = 400, **kw) -> ServiceError:
    return ServiceError(code, ka, en, status=status, **kw)


class MandateService:
    def __init__(self, kid: str, key: bytes, store: MemoryStore | None = None, clock: Clock = utcnow):
        self.kid, self._key = kid, key
        self.store = store or MemoryStore()
        self.now = clock

    # ---------- დამხმარე ----------

    def _sign(self, model) -> dict:
        doc = model.model_dump(mode="json")
        doc["signature"] = hmac_sign(doc, self._key, self.kid)
        return doc

    def _get(self, mandate_id: str, mtype: str) -> dict:
        doc = self.store.get(mandate_id)
        if doc is None or doc.get("type") != mtype:
            raise _err("NOT_FOUND", "მანდატი ვერ მოიძებნა", f"{mtype} {mandate_id} not found", 404)
        return doc

    def get(self, mandate_id: str) -> dict:
        doc = self.store.get(mandate_id)
        if doc is None:
            raise _err("NOT_FOUND", "მანდატი ვერ მოიძებნა", f"{mandate_id} not found", 404)
        return doc

    def _active_intent(self, intent_id: str) -> dict:
        intent = self._get(intent_id, "intent_mandate")
        state = self.store.intent_state[intent_id]
        tid = intent["trace_id"]
        if state == "pending_user":
            raise _err("INTENT_NOT_APPROVED", "მომხმარებელს ჯერ არ დაუდასტურებია მიზანი",
                       "Intent mandate is not approved yet", 409, trace_id=tid)
        if state == "revoked":
            raise _err("MANDATE_REVOKED", "მომხმარებელმა მანდატი გააუქმა", "Intent mandate revoked", 409, trace_id=tid)
        if state == "consumed":
            raise _err("INTENT_CONSUMED", "ამ მიზნით გადახდა უკვე შესრულდა",
                       "Intent mandate already used for a payment", 409, trace_id=tid)
        if _parse_dt(intent["expires_at"]) <= self.now():
            raise _err("MANDATE_EXPIRED", "მანდატს ვადა გაუვიდა, საჭიროა ახალი დასტური",
                       "Intent mandate expired", 409, trace_id=tid)
        return intent

    # ---------- Intent ----------

    def propose_intent(self, req: ProposeIntentRequest) -> dict:
        now = self.now()
        intent = IntentMandate(
            id=new_id("im"), trace_id=req.trace_id or new_id("tr"), user_id=req.user_id,
            natural_language_ka=req.natural_language_ka, constraints=req.constraints,
            hitl_policy=req.hitl_policy, status="pending_user", created_at=now,
            expires_at=now + timedelta(hours=req.ttl_hours),
        )
        doc = intent.model_dump(mode="json")
        with self.store.lock:
            self.store.put(doc)
            self.store.intent_state[intent.id] = "pending_user"
        return doc

    def approve_intent(self, intent_id: str, method: str = "ui_click") -> dict:
        with self.store.lock:
            doc = self._get(intent_id, "intent_mandate")
            if self.store.intent_state[intent_id] != "pending_user":
                raise _err("INTENT_NOT_PENDING", "ეს მიზანი უკვე დადასტურებული ან გაუქმებულია",
                           "Intent is not pending approval", 409, trace_id=doc["trace_id"])
            intent = IntentMandate.model_validate(doc)
            intent.status = "active"
            intent.approved_by = ApprovedBy(method=method, at=self.now())
            signed = self._sign(intent)
            self.store.put(signed)
            self.store.intent_state[intent_id] = "active"
            return signed

    def revoke_intent(self, intent_id: str) -> dict:
        with self.store.lock:
            doc = self._get(intent_id, "intent_mandate")
            self.store.intent_state[intent_id] = "revoked"
            return {"id": intent_id, "state": "revoked", "trace_id": doc["trace_id"]}

    def state(self, mandate_id: str) -> str | None:
        return self.store.intent_state.get(mandate_id) or self.store.cart_state.get(mandate_id)

    # ---------- Cart ----------

    def _check_cart(self, intent: dict, req: CartRequest, items: list[CartItem], eta) -> list[Reason]:
        c = intent["constraints"]
        policy = HitlPolicy.model_validate(intent["hitl_policy"])
        q = req.quote
        reasons: list[Reason] = []

        def add(code: str, sev: str, ka: str) -> None:
            reasons.append(Reason(code=code, severity=sev, detail_ka=ka))

        if req.merchant.id not in c["allowed_merchants"] or q.merchant_id != req.merchant.id:
            add("MERCHANT_NOT_ALLOWED", "high", f"მაღაზია {req.merchant.id} დაშვებულ სიაში არ არის.")
        bad_cats = sorted({i.category for i in items} - set(c["categories"]))
        if bad_cats:
            add("CATEGORY_NOT_ALLOWED", "high", f"კატეგორია {', '.join(bad_cats)} მიზანს არ ემთხვევა.")
        qty = sum(i.quantity for i in items)
        if qty > c["max_items"]:
            add("QUANTITY_EXCEEDED", "high", f"კალათაში {qty} ნივთია, ნებადართულია {c['max_items']}.")
        currencies = {q.total.currency, q.shipping.amount.currency, c["max_total"]["currency"]}
        currencies |= {i.unit_price.currency for i in items}
        if len(currencies) != 1:
            add("CURRENCY_MISMATCH", "high", "ვალუტები ერთმანეთს არ ემთხვევა.")
        computed = sum(i.unit_price.amount_minor * i.quantity for i in items) + q.shipping.amount.amount_minor
        if computed != q.total.amount_minor:
            add("TOTAL_MISMATCH", "high", f"ჯამი არ ემთხვევა: ნივთები+მიწოდება {_gel(computed)}, "
                                          f"შეთავაზებაში {_gel(q.total.amount_minor)}.")
        if q.expires_at <= self.now():
            add("QUOTE_EXPIRED", "high", "მაღაზიის შეთავაზებას ვადა გაუვიდა.")

        limit, total = c["max_total"]["amount_minor"], q.total.amount_minor
        if total > limit:
            over = total - limit
            pct = over * 100 / limit if limit else 100
            sev = "medium" if pct <= policy.over_budget_ask_up_to_pct else "high"
            add("OVER_BUDGET", sev, f"ფასი {_gel(total)}-ია, ლიმიტი {_gel(limit)}. "
                                    f"გადაჭარბება {_gel(over)} ({pct:.0f}%).")
        if c.get("deliver_by") and eta > _parse_dt(c["deliver_by"]).date():
            sev = "medium" if policy.late_delivery == "ask_human" else "high"
            add("DELIVERY_LATE", sev, f"მიწოდება {eta.isoformat()}-ზეა, საჭიროა "
                                      f"{_parse_dt(c['deliver_by']).date().isoformat()}-მდე.")
        return reasons

    def create_cart(self, req: CartRequest) -> CartResult:
        with self.store.lock:
            intent = self._active_intent(req.intent_id)
            info = {p.sku: p for p in req.products}
            missing = [i.sku for i in req.quote.items if i.sku not in info]
            if missing:
                raise _err("PRODUCT_INFO_MISSING", "პროდუქტის მონაცემები აკლია",
                           f"product info missing for {missing}", 422, trace_id=intent["trace_id"])
            items = [
                CartItem(sku=i.sku, title_ka=info[i.sku].title_ka, category=info[i.sku].category,
                         attributes={"size": i.size} if i.size else {}, quantity=i.quantity,
                         unit_price=i.unit_price)
                for i in req.quote.items
            ]
            q = req.quote
            quote_hash = q.quote_hash or sha256_hash(q.model_dump(mode="json", exclude={"quote_hash"}))
            reasons = self._check_cart(intent, req, items, q.delivery_eta)
            if any(r.severity == "high" for r in reasons):
                return CartResult(status="rejected", reasons=reasons)

            now = self.now()
            cart = CartMandate(
                id=new_id("cm"), trace_id=intent["trace_id"], intent_id=intent["id"],
                intent_hash=sha256_hash(intent), merchant=req.merchant,
                quote=QuoteRef(quote_id=q.quote_id, quote_hash=quote_hash, expires_at=q.expires_at),
                items=items, shipping=Shipping(amount=q.shipping.amount, eta=q.delivery_eta, city=q.shipping.city),
                total=q.total, created_at=now,
                expires_at=min(q.expires_at, _parse_dt(intent["expires_at"])),
            )
            if reasons:  # მხოლოდ medium: საჭიროა ადამიანის დასტური
                doc = cart.model_dump(mode="json")
                self.store.put(doc)
                self.store.cart_state[cart.id] = "pending_human"
                return CartResult(status="needs_human", cart_id=cart.id, cart=cart, reasons=reasons)
            signed = self._sign(cart)
            self.store.put(signed)
            self.store.cart_state[cart.id] = "signed"
            return CartResult(status="signed", cart_id=cart.id, cart=CartMandate.model_validate(signed))

    def decide_cart(self, cart_id: str, choice: str) -> CartResult:
        with self.store.lock:
            doc = self._get(cart_id, "cart_mandate")
            if self.store.cart_state[cart_id] != "pending_human":
                raise _err("CART_NOT_PENDING", "ეს კალათა დასტურს არ ელოდება",
                           "Cart is not waiting for human approval", 409, trace_id=doc["trace_id"])
            if choice == "reject":
                self.store.cart_state[cart_id] = "rejected"
                return CartResult(status="rejected", cart_id=cart_id, reasons=[
                    Reason(code="HUMAN_REJECTED", severity="high", detail_ka="მომხმარებელმა უარყო.")])
            self._active_intent(doc["intent_id"])
            cart = CartMandate.model_validate(doc)
            if cart.expires_at <= self.now():
                raise _err("MANDATE_EXPIRED", "კალათას ვადა გაუვიდა", "Cart expired", 409, trace_id=cart.trace_id)
            cart.human_approval_id = new_id("ha")
            signed = self._sign(cart)
            self.store.put(signed)
            self.store.cart_state[cart_id] = "signed"
            return CartResult(status="signed", cart_id=cart_id, cart=CartMandate.model_validate(signed))

    # ---------- Payment ----------

    def create_payment(self, req: PaymentRequest) -> dict:
        with self.store.lock:
            cart = self._get(req.cart_id, "cart_mandate")
            tid = cart["trace_id"]
            if req.cart_id in self.store.payment_by_cart:
                raise _err("DUPLICATE_PAYMENT", "ამ კალათისთვის გადახდა უკვე შექმნილია",
                           "Payment mandate already exists for this cart", 409, trace_id=tid,
                           details={"payment_mandate_id": self.store.payment_by_cart[req.cart_id]})
            state = self.store.cart_state[req.cart_id]
            if state != "signed":
                raise _err("CART_NOT_SIGNED", "კალათა ხელმოწერილი არ არის",
                           f"Cart state is {state}", 409, trace_id=tid)
            intent = self._active_intent(cart["intent_id"])
            problems = self.verify_chain(intent, cart)
            if not problems.valid:
                raise _err("CHAIN_MISMATCH", "მანდატების ჯაჭვი არ ემთხვევა", "Mandate chain invalid", 409,
                           trace_id=tid, details=problems.model_dump())
            now = self.now()
            pm = PaymentMandate(
                id=new_id("pm"), trace_id=tid, cart_id=cart["id"], cart_hash=sha256_hash(cart),
                payee=Payee(merchant_id=cart["merchant"]["id"], name_ka=cart["merchant"]["name_ka"]),
                amount=cart["total"], payment_method=req.payment_method,
                firewall_decision_id=req.firewall_decision_id, human_approval_id=cart.get("human_approval_id"),
                created_at=now, expires_at=min(now + PAYMENT_TTL, _parse_dt(cart["expires_at"])),
            )
            signed = self._sign(pm)
            self.store.put(signed)
            self.store.payment_by_cart[cart["id"]] = pm.id
            self.store.cart_state[cart["id"]] = "paid"
            self.store.intent_state[intent["id"]] = "consumed"
            return signed

    # ---------- შემოწმება ----------

    def verify_mandate(self, doc: dict) -> VerifyResult:
        errors: list[VerifyError] = []
        mid = doc.get("id") if isinstance(doc, dict) else None
        if not isinstance(doc, dict) or doc.get("type") not in {"intent_mandate", "cart_mandate", "payment_mandate"}:
            return VerifyResult(valid=False, errors=[VerifyError(code="UNKNOWN_TYPE", mandate_id=mid,
                                                                 detail="not a mandate")])
        if not hmac_verify(doc, {self.kid: self._key}):
            errors.append(VerifyError(code="MANDATE_SIGNATURE_INVALID", mandate_id=mid, detail="bad or missing HMAC"))
        try:
            if _parse_dt(doc["expires_at"]) <= self.now():
                errors.append(VerifyError(code="MANDATE_EXPIRED", mandate_id=mid, detail=doc["expires_at"]))
        except (KeyError, ValueError, AttributeError):
            errors.append(VerifyError(code="MANDATE_EXPIRED", mandate_id=mid, detail="missing expires_at"))
        if doc["type"] == "intent_mandate" and self.store.intent_state.get(mid) == "revoked":
            errors.append(VerifyError(code="MANDATE_REVOKED", mandate_id=mid, detail="revoked by user"))
        return VerifyResult(valid=not errors, errors=errors)

    def verify_chain(self, intent: dict, cart: dict, payment: dict | None = None) -> VerifyResult:
        errors: list[VerifyError] = []
        for doc in (intent, cart, payment):
            if doc is not None:
                errors += self.verify_mandate(doc).errors

        def mismatch(mid: str | None, detail: str) -> None:
            errors.append(VerifyError(code="CHAIN_MISMATCH", mandate_id=mid, detail=detail))

        try:
            if cart.get("intent_id") != intent.get("id"):
                mismatch(cart.get("id"), "cart.intent_id != intent.id")
            if cart.get("intent_hash") != sha256_hash(intent):
                mismatch(cart.get("id"), "cart.intent_hash != sha256(intent)")
            if cart.get("trace_id") != intent.get("trace_id"):
                mismatch(cart.get("id"), "trace_id differs")
            if cart["merchant"]["id"] not in intent["constraints"]["allowed_merchants"]:
                mismatch(cart.get("id"), "merchant not in intent.allowed_merchants")
            if payment is not None:
                if payment.get("cart_id") != cart.get("id"):
                    mismatch(payment.get("id"), "payment.cart_id != cart.id")
                if payment.get("cart_hash") != sha256_hash(cart):
                    mismatch(payment.get("id"), "payment.cart_hash != sha256(cart)")
                if payment.get("amount") != cart.get("total"):
                    mismatch(payment.get("id"), "payment.amount != cart.total")
                if payment.get("payee", {}).get("merchant_id") != cart["merchant"]["id"]:
                    mismatch(payment.get("id"), "payee != cart.merchant")
                if payment.get("trace_id") != cart.get("trace_id"):
                    mismatch(payment.get("id"), "trace_id differs")
        except (KeyError, TypeError) as exc:
            mismatch(None, f"malformed mandate: {exc}")
        return VerifyResult(valid=not errors, errors=errors)
