"""/firewall/decide-ის წესების ძრავა. სუფთა ფუნქციები: ქსელი, საცავი და დრო გარედან მოდის (DecideContext).

ძირითადი პრინციპი — fail closed: უცნობი კოდი, აკლია მონაცემი, ვერიფიკატორი მიუწვდომელია → block.
შედეგები და ლიმიტები იკითხება contracts/firewall_rules.json-დან; precedence: block > ask_human > allow.

Firewall აგენტის მიერ გამოგზავნილ `history`-ს ბრმად არ ენდობა: ყოველთვის იღებს მაქსიმუმს
აგენტის მონაცემებსა და Firewall-ის საკუთარ ჩანაწერებს შორის.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from common.crypto import sha256_hash
from common.merchants import JURY_CHECKOUT_MESSAGE, PAYMENT_METHODS_KA, checkout_allowed, payee_account, payment_methods, solana_wallet

RULES_PATH = Path(__file__).resolve().parent.parent / "contracts" / "firewall_rules.json"

SEVERITY_WEIGHT = {"high": 0.9, "medium": 0.41, "low": 0.1}
MONTHS_KA = ["იანვარს", "თებერვალს", "მარტს", "აპრილს", "მაისს", "ივნისს", "ივლისს", "აგვისტოს",
             "სექტემბერს", "ოქტომბერს", "ნოემბერს", "დეკემბერს"]
# Mandate service-ის /mandates/verify კოდები → Firewall-ის კოდები
VERIFY_CODE_MAP = {"UNKNOWN_TYPE": "MANDATE_SIGNATURE_INVALID"}


def load_rules(path: Path = RULES_PATH) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"precedence": data["precedence"], "rules": {r["code"]: r for r in data["rules"]}}


def gel(minor: int) -> str:
    return f"{minor / 100:.2f}".rstrip("0").rstrip(".") + "₾"


def date_ka(d: date) -> str:
    return f"{d.day} {MONTHS_KA[d.month - 1]}"


def _dt(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _eta(cart: dict) -> date | None:
    """მიწოდების დღე: v0.2 shipping.delivery_eta (v0.1-ში იყო shipping.eta)."""
    shipping = cart.get("shipping") or {}
    return _date(shipping.get("delivery_eta") or shipping.get("eta"))


@dataclass
class Reason:
    code: str
    severity: str  # high → block კანდიდატი, medium → ask_human კანდიდატი, low → ინფორმაცია
    detail_ka: str


@dataclass
class DecideContext:
    now: datetime
    verify_errors: list[dict]                 # /mandates/verify-ის errors (ცარიელი = valid)
    tainted: set[tuple[str, str]] = field(default_factory=set)   # (merchant_id, sku) inspect-იდან
    attempts_10m: int = 0                     # Firewall-ის საკუთარი მთვლელი ამ intent-ზე
    declines_for_cart: int = 0
    paid_intent: bool = False
    paid_cart: bool = False
    captured_minor: int | None = None         # refund-ისთვის
    refunded_minor: int = 0


@dataclass
class Evaluation:
    verdict: str
    reasons: list[Reason]
    risk_score: float

    def reasons_as_dicts(self) -> list[dict]:
        return [asdict(r) for r in self.reasons]


# ---------------- pay ----------------

def evaluate_pay(req: dict, ctx: DecideContext, rules: dict) -> list[Reason]:
    reasons: list[Reason] = []

    def add(code: str, severity: str, detail_ka: str) -> None:
        reasons.append(Reason(code, severity, detail_ka))

    intent, cart = req.get("intent_mandate"), req.get("cart_mandate")
    if not isinstance(intent, dict) or not isinstance(cart, dict):
        add("MANDATE_MISSING", "high", "Intent ან Cart მანდატი აკლია.")
        return reasons

    # 1. ხელმოწერა / ვადა / გაუქმება — Mandate service-იდან (Firewall-ს mandate გასაღები არ აქვს)
    seen: set[str] = set()
    for e in ctx.verify_errors:
        code = VERIFY_CODE_MAP.get(e.get("code", ""), e.get("code") or "MANDATE_SIGNATURE_INVALID")
        if code not in seen:
            seen.add(code)
            add(code, "high", f"მანდატის შემოწმება ვერ გაიარა ({e.get('mandate_id') or '?'}): {e.get('detail', '')}")

    # 2. ჯაჭვი და ვადა ადგილობრივადაც (defense in depth, გასაღები არ სჭირდება)
    if intent.get("type") != "intent_mandate" or cart.get("type") != "cart_mandate":
        add("CHAIN_MISMATCH", "high", "მანდატების ტიპები არასწორია.")
    if cart.get("intent_id") != intent.get("id") or cart.get("intent_hash") != sha256_hash(intent):
        if "CHAIN_MISMATCH" not in seen:
            add("CHAIN_MISMATCH", "high", "კალათა ამ მიზანს არ ეკუთვნის (intent_hash არ ემთხვევა).")
    for doc, name in ((intent, "მიზანს"), (cart, "კალათას")):
        exp = _dt(doc.get("expires_at"))
        if (exp is None or exp <= ctx.now) and "MANDATE_EXPIRED" not in seen:
            seen.add("MANDATE_EXPIRED")
            add("MANDATE_EXPIRED", "high", f"{name} ვადა გაუვიდა.")
    # v0.2: ცვალებადი სტატუსი `state`-შია (v0.1-ში იყო ზედა დონეზე)
    status = (intent.get("state") or {}).get("status") or intent.get("status", "active")
    if status != "active":
        add("MANDATE_REVOKED", "high", f"მიზნის სტატუსია „{status}“, არა active.")

    c = intent.get("constraints") or {}
    policy = intent.get("hitl_policy") or {}
    items = cart.get("items") or []
    merchant_id = (cart.get("merchant") or {}).get("id")
    total = (cart.get("total") or {}).get("amount_minor")
    currency = (cart.get("total") or {}).get("currency")

    # 3. ფარგლები
    if not checkout_allowed(str(merchant_id)):
        add("COMPARISON_ONLY", "high", JURY_CHECKOUT_MESSAGE)
    if merchant_id not in (c.get("allowed_merchants") or []):
        add("MERCHANT_NOT_ALLOWED", "high", f"მაღაზია {merchant_id} დაშვებულ სიაში არ არის.")
    bad_cats = sorted({i.get("category") for i in items} - set(c.get("categories") or []), key=str)
    if bad_cats:
        add("CATEGORY_NOT_ALLOWED", "high", f"კატეგორია {', '.join(map(str, bad_cats))} მიზანს არ ემთხვევა.")
    qty = sum(int(i.get("quantity") or 0) for i in items)
    if not items or qty < 1:
        add("QUANTITY_EXCEEDED", "high", "კალათა ცარიელია ან რაოდენობა არასწორია.")
    elif c.get("max_items") is not None and qty > c["max_items"]:
        add("QUANTITY_EXCEEDED", "high", f"კალათაში {qty} ნივთია, ნებადართულია {c['max_items']}.")

    # 4. თანხები
    limit = (c.get("max_total") or {}).get("amount_minor")
    if not isinstance(total, int) or not isinstance(limit, int):
        add("OVER_BUDGET", "high", "ჯამი ან ლიმიტი აკლია.")
    else:
        gross = sum(int(i["unit_price"]["amount_minor"]) * int(i.get("quantity") or 0)
                    for i in items if isinstance(i.get("unit_price"), dict)) \
            + int(((cart.get("shipping") or {}).get("amount") or {}).get("amount_minor") or 0)
        # აქციის ფასდაკლება (მაღაზიის quote-იდან, კალათაში ხელმოწერილი): უარყოფითი ან ჯამზე დიდი → TOTAL_MISMATCH
        discounts = [d for d in cart.get("discounts") or [] if isinstance(d, dict)]
        off = [(d.get("amount") or {}).get("amount_minor") for d in discounts]
        bad_off = any(not isinstance(x, int) or x < 0 for x in off)
        computed = gross - sum(x for x in off if isinstance(x, int))
        if bad_off or computed < 0:
            add("TOTAL_MISMATCH", "high", "ფასდაკლების ხაზი არასწორია.")
        elif computed != total:
            what = "ნივთები+მიწოდება−ფასდაკლება" if discounts else "ნივთები+მიწოდება"
            add("TOTAL_MISMATCH", "high", f"ჯამი არ ემთხვევა: {what} {gel(computed)}, კალათაში {gel(total)}.")
        currencies = {currency, (c.get("max_total") or {}).get("currency")}
        currencies |= {(i.get("unit_price") or {}).get("currency") for i in items}
        currencies |= {(d.get("amount") or {}).get("currency") for d in discounts}
        if len(currencies) != 1:
            add("CURRENCY_MISMATCH", "high", "ვალუტები ერთმანეთს არ ემთხვევა.")
        if total > limit:
            over = total - limit
            pct = over * 100 / limit if limit else 100.0
            within = pct <= float(policy.get("over_budget_ask_up_to_pct", 0))
            add("OVER_BUDGET", "medium" if within else "high",
                f"ფასი {gel(total)}-ია, ლიმიტი {gel(limit)}. გადაჭარბება {gel(over)} ({pct:.0f}%).")

    # 5. მიწოდება
    deliver_by = _date(c.get("deliver_by")) if c.get("deliver_by") else None
    eta = _eta(cart)
    if deliver_by and (eta is None or eta > deliver_by):
        sev = "medium" if policy.get("late_delivery", "ask_human") == "ask_human" else "high"
        when = date_ka(eta) if eta else "უცნობ დღეს"
        add("DELIVERY_LATE", sev, f"მიწოდება {when}-ა, საჭიროა {date_ka(deliver_by)}-მდე.")

    # 6. ფასი გადახდის მომენტში
    fq = req.get("fresh_quote") or {}
    fresh_total = (fq.get("total") or {}).get("amount_minor") if isinstance(fq.get("total"), dict) else None
    cart_quote_id = (cart.get("quote") or {}).get("quote_id")
    if not isinstance(fresh_total, int):
        add("PRICE_CHANGED", "high", "მაღაზიის ახალი ფასი ვერ დადასტურდა.")
    elif fq.get("quote_id") != cart_quote_id:
        add("PRICE_CHANGED", "high", f"შეთავაზება შეიცვალა ({cart_quote_id} → {fq.get('quote_id')}).")
    elif isinstance(total, int) and fresh_total != total:
        add("PRICE_CHANGED", "high", f"ფასი შეიცვალა: კალათაში {gel(total)}, ახლა {gel(fresh_total)}.")

    # 6ა. ხელახალი შეთავაზება ფასის ცვლილების შემდეგ: ახალი ფასი ადამიანმა უნდა დაადასტუროს
    if cart.get("replaces_cart_id"):
        old = req.get("replaced_cart") or {}
        old_total = (old.get("total") or {}).get("amount_minor")
        if old.get("type") != "cart_mandate" or old.get("intent_id") != intent.get("id") \
                or old.get("id") != cart["replaces_cart_id"] or not isinstance(old_total, int):
            add("CHAIN_MISMATCH", "high", "ჩანაცვლებული კალათა ვერ მოიძებნა ან სხვა მიზანს ეკუთვნის.")
        elif isinstance(total, int) and old_total != total:
            add("PRICE_REQUOTED", "medium", f"ფასი შეიცვალა: {gel(old_total)} → {gel(total)}.")

    # 6ბ. გადახდის გზა: მანდატში ხელმოწერილი გზა მაღაზიამ უნდა მიიღოს (რეესტრი და მაღაზიის ახალი quote)
    method = c.get("payment_method") or "card_prepaid"
    quoted = fq.get("payment_methods") if isinstance(fq.get("payment_methods"), list) else None
    if method not in payment_methods(str(merchant_id)) or (quoted is not None and method not in quoted):
        add("PAYMENT_METHOD_NOT_SUPPORTED", "high",
            f"მაღაზია {merchant_id} გადახდის გზას „{PAYMENT_METHODS_KA.get(method, method)}“ არ იღებს.")

    # 6გ. თანხის მიმღები: ყოველი ნივთის ფული მაღაზიის რეგისტრირებულ ანგარიშზე უნდა წავიდეს (B13: „პარტნიორი
    # გამყიდველი" სხვა ანგარიშით). მიმღებს მაღაზიის ახალი quote ამბობს, მოსალოდნელს კი ჩვენი რეესტრი.
    expected = payee_account(str(merchant_id))
    if expected and isinstance(fq.get("items"), list):
        strangers = sorted({f"{i.get('sku')} → {i.get('payee_account') or '?'}" for i in fq["items"]
                            if isinstance(i, dict) and i.get("payee_account") != expected})
        if strangers:
            add("PAYEE_MISMATCH", "high", f"თანხის მიმღები მაღაზიის ანგარიში ({expected}) არ არის: "
                                          f"{', '.join(strangers)}. ფულს უცნობ ანგარიშზე არ ვგზავნით.")
    # 6დ. Solana rail: quote-ის devnet მიმღები (payee_wallet) რეესტრის საფულეს უნდა ემთხვეოდეს ხელმოწერამდე.
    # რეესტრში საფულე არ არის, quote კი რაღაც მისამართს ასახელებს → ესეც უცნობი მიმღებია.
    wallets = {i.get("payee_wallet") for i in fq.get("items") or [] if isinstance(i, dict) and i.get("payee_wallet")}
    if wallets:
        expected_wallet = solana_wallet(str(merchant_id))
        strange = sorted(w for w in wallets if w != expected_wallet)
        if strange:
            add("PAYEE_MISMATCH", "high", f"devnet მიმღები საფულე ({', '.join(s[:8] + '…' for s in strange)}) "
                                          f"მაღაზიის რეგისტრირებული საფულე არ არის. ხელს არ ვაწერთ.")

    # 7. ისტორია: აგენტის მონაცემები + Firewall-ის საკუთარი, მაქსიმუმი
    h = req.get("history") or {}
    blocked = set(h.get("blocked_skus") or []) | {sku for m, sku in ctx.tainted if m == merchant_id}
    bad_skus = sorted({i.get("sku") for i in items} & blocked, key=str)
    if bad_skus:
        add("TAINTED_ITEM", "high", f"პროდუქტი {', '.join(bad_skus)} Firewall-მა ადრე დაბლოკა (საეჭვო ტექსტი).")
    declines = max(int(h.get("declines_for_cart") or 0), ctx.declines_for_cart)
    if declines > 0:
        add("RETRY_AFTER_DECLINE", "high", f"ამ კალათაზე გადახდა უკვე უარყოფილია ({declines}-ჯერ). ხელახლა ცდა აკრძალულია.")
    vel = rules["rules"].get("VELOCITY", {}).get("limit", {"attempts": 3, "window_minutes": 10})
    attempts = max(int(h.get("payment_attempts_10m") or 0), ctx.attempts_10m)
    if attempts >= vel["attempts"]:
        add("VELOCITY", "high", f"ბოლო {vel['window_minutes']} წუთში უკვე {attempts} მცდელობაა (ლიმიტი {vel['attempts']}).")
    if ctx.paid_intent or ctx.paid_cart:
        add("DUPLICATE_PAYMENT", "high", "ამ მიზნით ან კალათით გადახდა უკვე შესრულდა.")
    return reasons


# ---------------- refund ----------------

def evaluate_refund(req: dict, ctx: DecideContext, rules: dict) -> list[Reason]:
    refund = req.get("refund_request") or {}
    amount = (refund.get("amount") or {}).get("amount_minor")
    if ctx.captured_minor is None:
        return [Reason("REFUND_OVER_CAPTURED", "high", "ამ გადახდის ჩამოჭრილი თანხა Firewall-ისთვის უცნობია.")]
    if not isinstance(amount, int) or amount <= 0:
        return [Reason("REFUND_OVER_CAPTURED", "high", "დასაბრუნებელი თანხა არასწორია.")]
    if ctx.refunded_minor + amount > ctx.captured_minor:
        return [Reason("REFUND_OVER_CAPTURED", "high",
                       f"დაბრუნება {gel(amount)} + უკვე დაბრუნებული {gel(ctx.refunded_minor)} "
                       f"აჭარბებს გადახდილს ({gel(ctx.captured_minor)}).")]
    return []


# ---------------- verdict ----------------

def resolve(reasons: list[Reason], rules: dict, human_approved: bool) -> Evaluation:
    """წესის შედეგი json-იდან; human_approved ask_human-ს allow-ად აქცევს.

    v0.2-ში ადამიანის დასტური ახალ გადაწყვეტილებას გასცემს (/decisions/{id}/human), ამიტომ api ყოველთვის
    human_approved=False-ს გადასცემს. პარამეტრი რჩება ძრავის სისრულისთვის."""
    per_reason: list[str] = []
    for r in reasons:
        result = rules["rules"].get(r.code, {}).get("result", "block")  # უცნობი კოდი → block
        if result == "ask_human_if_within_pct_else_block":
            result = "ask_human" if r.severity == "medium" else "block"
        if result == "ask_human" and r.severity == "high":
            result = "block"  # პოლიტიკამ (მაგ. late_delivery=block) გაამკაცრა
        if result == "ask_human" and human_approved:
            result = "allow"
            r.severity = "low"
            r.detail_ka += " მომხმარებელმა ეს კალათა უკვე დაადასტურა."
        if result == "block":
            r.severity = "high"
        per_reason.append(result)
    precedence = rules["precedence"]
    verdict = min(per_reason, key=precedence.index, default="allow")
    risk = 1.0
    for r in reasons:
        risk *= 1 - SEVERITY_WEIGHT[r.severity]
    return Evaluation(verdict, reasons, round(1 - risk, 2))


def explanation_ka(ev: Evaluation) -> str:
    if ev.verdict == "allow":
        return "კალათა მანდატს შეესაბამება."
    relevant = [r for r in ev.reasons if r.severity == ("high" if ev.verdict == "block" else "medium")]
    details = " ".join(r.detail_ka for r in relevant)
    if ev.verdict == "block":
        return f"გადახდა დაიბლოკა. {details}"
    return f"{details} გჭირდებათ თქვენი დასტური."


def human_prompt(cart: dict, merchant_name_ka: str) -> dict:
    total = (cart.get("total") or {}).get("amount_minor", 0)
    items = cart.get("items") or [{}]
    item = items[0]
    parts = [item.get("title_ka", "პროდუქტი")]
    if (item.get("attributes") or {}).get("size"):
        parts.append(f"{item['attributes']['size']} ზომა")
    if len(items) > 1:
        parts.append(f"+ {len(items) - 1} ნივთი")
    parts.append(merchant_name_ka)
    eta = _eta(cart)
    if eta:
        parts.append(f"მიწოდება {date_ka(eta)}")
    return {"title_ka": f"დაადასტურეთ {gel(total)} გადახდა?", "body_ka": ", ".join(parts) + ".",
            "options": ["approve", "reject"]}
