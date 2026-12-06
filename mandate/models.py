"""AP2-ის სტილის მანდატები v0.2: Intent → Cart → Payment (contracts/*_mandate.json).

ხელმოწერილი ნაწილი შექმნის (Intent-ის შემთხვევაში დასტურის) შემდეგ აღარ იცვლება. ცვალებადი
სტატუსი ცალკე `state` ობიექტშია და ჰეშსა და ხელმოწერაში არ შედის.
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from common.models import Money, Signature


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- სტატუსები ----------

IntentStatus = Literal["pending_user", "awaiting_funds", "active", "consumed", "revoked", "expired",
                       "funding_failed"]
CartStatus = Literal["signed", "paid", "ordered", "expired", "abandoned"]  # ordered: გადახდა კურიერთან
PaymentStatus = Literal["issued", "used", "expired"]

INTENT_TERMINAL = {"consumed", "revoked", "expired", "funding_failed"}
CART_TERMINAL = {"paid", "ordered", "expired", "abandoned"}
PAYMENT_TERMINAL = {"used", "expired"}


class IntentState(_Strict):
    status: IntentStatus
    hold_id: str | None = None
    updated_at: datetime


class CartState(_Strict):
    status: CartStatus
    updated_at: datetime


class PaymentState(_Strict):
    status: PaymentStatus
    updated_at: datetime


# ---------- Intent ----------

PaymentMethod = Literal["card_prepaid", "card_on_delivery", "cash_on_delivery", "solana_devnet"]
ON_DELIVERY = {"card_on_delivery", "cash_on_delivery"}


class Constraints(_Strict):
    categories: list[str] = Field(min_length=1)
    item_hints: dict[str, str] = {}
    max_total: Money
    max_items: int = Field(default=1, ge=1, le=20)
    allowed_merchants: list[str] = Field(min_length=1)
    deliver_by: datetime | None = None
    payment_method: PaymentMethod = "card_prepaid"  # ხელმოწერილია: მაღაზია ამ გზას უნდა იღებდეს (Firewall)


class ShipTo(_Strict):
    """მიწოდების მისამართი. Intent-ის ხელმოწერილ ნაწილშია: ადამიანი მას ადასტურებს და მერე აღარ იცვლება."""
    recipient_ka: str = Field(min_length=2, max_length=100)
    phone: str = Field(pattern=r"^\+?[0-9][0-9 ()-]{7,18}[0-9]$")
    city: str = Field(min_length=2, max_length=60)
    address_ka: str = Field(min_length=5, max_length=200)
    note_ka: str | None = Field(default=None, max_length=200)


class HitlPolicy(_Strict):
    over_budget_ask_up_to_pct: int = Field(default=20, ge=0, le=100)
    late_delivery: Literal["ask_human", "block"] = "ask_human"


class Funding(_Strict):
    """intent რეჟიმში preauth_hold (hold_amount = max_total × (1 + pct/100)), cart რეჟიმში pay_on_cart.
    on_delivery: გადახდა კურიერთან (ბარათით ან ნაღდით), ბარათზე არაფერი იბლოკება და TBC არ მონაწილეობს.
    merchant_checkout: მაღაზია ბარათს თავისი ბანკით ჭრის (common/merchants.py checkout="merchant"), ჩვენი hold არ არის."""
    mode: Literal["preauth_hold", "pay_on_cart", "on_delivery", "merchant_checkout"]
    hold_amount: Money | None = None


ApprovalMethod = Literal["ui_click", "voice", "test"]


class ApprovedBy(_Strict):
    method: ApprovalMethod
    at: datetime


class IntentMandate(_Strict):
    type: Literal["intent_mandate"] = "intent_mandate"
    version: Literal["2"] = "2"
    id: str
    trace_id: str
    user_id: str
    natural_language_ka: str
    constraints: Constraints
    ship_to: ShipTo
    hitl_policy: HitlPolicy = HitlPolicy()
    funding: Funding
    human_present_at_purchase: bool
    approved_by: ApprovedBy | None = None
    created_at: datetime
    expires_at: datetime
    signature: Signature | None = None
    state: IntentState | None = None


# ---------- Cart ----------

class MerchantRef(_Strict):
    id: str
    name_ka: str


class QuoteRef(_Strict):
    quote_id: str
    quote_hash: str
    expires_at: datetime


class CartItem(_Strict):
    sku: str
    title_ka: str
    category: str
    attributes: dict[str, str] = {}
    quantity: int = Field(ge=1)
    unit_price: Money


class Discount(_Strict):
    """აქციის ფასდაკლება: მხოლოდ მაღაზიის quote-იდან (არასოდეს პროდუქტის ტექსტიდან ან აგენტისგან). ჯამს აკლდება."""
    promo_id: str
    title_ka: str
    amount: Money


class Shipping(_Strict):
    amount: Money
    delivery_eta: datetime
    city: str
    address: ShipTo  # Intent-იდან (მაღაზიას სჭირდება მიწოდებისთვის)


class CartMandate(_Strict):
    type: Literal["cart_mandate"] = "cart_mandate"
    version: Literal["2"] = "2"
    id: str
    trace_id: str
    intent_id: str
    intent_hash: str
    merchant: MerchantRef
    quote: QuoteRef
    items: list[CartItem] = Field(min_length=1)
    shipping: Shipping
    discounts: list[Discount] = []
    total: Money
    replaces_cart_id: str | None = None  # ფასის ცვლილებისას: რომელ (გადაუხდელ) კალათას ცვლის ეს კალათა
    created_at: datetime
    expires_at: datetime
    signature: Signature | None = None
    state: CartState | None = None


# ---------- Payment ----------

class Payee(_Strict):
    merchant_id: str
    name_ka: str


class PaymentFunding(_Strict):
    mode: Literal["preauth_hold", "pay_on_cart", "on_delivery", "merchant_checkout"]
    hold_id: str | None = None
    provider: Literal["tbc_checkout", "mock", "courier", "merchant_checkout"] = "tbc_checkout"


class PaymentMandate(_Strict):
    type: Literal["payment_mandate"] = "payment_mandate"
    version: Literal["2"] = "2"
    id: str
    trace_id: str
    intent_id: str
    cart_id: str
    cart_hash: str
    payee: Payee
    amount: Money
    funding: PaymentFunding
    firewall_decision_id: str
    human_approval_id: str | None = None
    created_at: datetime
    expires_at: datetime
    signature: Signature | None = None
    state: PaymentState | None = None


# ---------- მაღაზიის quote (get_quote-ის პასუხი, contracts/quote.json) ----------

class QuoteItem(_Strict):
    sku: str
    title_ka: str
    category: str
    quantity: int = Field(ge=1)
    size: str | None = None
    unit_price: Money
    payee_account: str | None = None  # ვის ერიცხება თანხა (Firewall: PAYEE_MISMATCH რეესტრთან)
    payee_wallet: str | None = None  # Solana devnet მიმღები (PAYMENT_MODE=solana; Firewall: PAYEE_MISMATCH)


class QuoteShipping(_Strict):
    amount: Money
    city: str


class Quote(_Strict):
    quote_id: str
    merchant_id: str
    items: list[QuoteItem] = Field(min_length=1)
    shipping: QuoteShipping
    discounts: list[Discount] = []
    total: Money
    delivery_eta: datetime
    expires_at: datetime
    payment_methods: list[str] = []  # მაღაზიის გადახდის გზები (Firewall: PAYMENT_METHOD_NOT_SUPPORTED)
    quote_hash: str


# ---------- Firewall-ის გადაწყვეტილება (/firewall/verify-ის შედეგი) ----------

class DecisionSubject(_Strict):
    action: Literal["pay", "refund"]
    intent_id: str
    cart_id: str
    cart_hash: str
    merchant_id: str
    amount: Money


class VerifiedDecision(BaseModel):
    """Firewall-მა დაადასტურა ხელმოწერა. human_approval_id ხელმოწერილი decision-იდან მოდის."""
    decision_id: str
    valid: bool
    verdict: Literal["allow", "ask_human", "block"] | None = None
    subject: DecisionSubject | None = None
    expires_at: datetime | None = None
    human_approval_id: str | None = None


# ---------- მოთხოვნები / პასუხები (API) ----------

class ProposeIntentRequest(_Strict):
    natural_language_ka: str = Field(min_length=1, max_length=2000)
    constraints: Constraints
    ship_to: ShipTo
    hitl_policy: HitlPolicy = HitlPolicy()
    user_id: str = "u_demo"
    trace_id: str | None = None
    ttl_hours: int = Field(default=24, ge=1, le=72)


class ApproveIntentRequest(_Strict):
    method: ApprovalMethod = "ui_click"


class FundingRequest(_Strict):
    """adapter → Mandate service: hold-ის შედეგი."""
    status: Literal["held", "failed"]
    hold_id: str


class CartRequest(_Strict):
    """აგენტი გადასცემს მხოლოდ id-ებს; quote-ს Mandate service თვითონ იღებს get_quote-ით."""
    intent_id: str
    merchant_id: str
    quote_id: str
    replaces_cart_id: str | None = None  # ფასი შეიცვალა → ახალი quote, ძველი კალათა იცვლება (abandoned)


class Reason(_Strict):
    code: str
    detail_ka: str


class CartResult(_Strict):
    status: Literal["signed", "rejected"]
    cart_id: str | None = None
    cart: dict | None = None
    reasons: list[Reason] = []


class PaymentRequest(_Strict):
    cart_id: str
    decision_id: str


class PaymentOutcomeRequest(_Strict):
    """adapter → Mandate service: გადახდის საბოლოო შედეგი."""
    status: Literal["captured", "pay_on_delivery", "failed", "expired"]


class VerifyRequest(_Strict):
    mandate: dict


class VerifyReason(_Strict):
    code: str
    mandate_id: str | None = None
    detail: str


class VerifyResult(_Strict):
    valid: bool
    chain_ok: bool
    status: str | None = None
    reasons: list[VerifyReason] = []
