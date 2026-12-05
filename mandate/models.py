"""AP2-ის სტილის მანდატები: Intent → Cart → Payment (contracts/*_mandate.json)."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from common.models import Money, Signature


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- Intent ----------

class Constraints(_Strict):
    categories: list[str] = Field(min_length=1)
    item_hints: dict[str, str] = {}
    max_total: Money
    max_items: int = Field(default=1, ge=1, le=20)
    allowed_merchants: list[str] = Field(min_length=1)
    deliver_by: datetime | None = None


class HitlPolicy(_Strict):
    over_budget_ask_up_to_pct: int = Field(default=20, ge=0, le=100)
    late_delivery: Literal["ask_human", "block"] = "ask_human"


class ApprovedBy(_Strict):
    method: Literal["ui_click", "voice", "test"]
    at: datetime


class IntentMandate(_Strict):
    type: Literal["intent_mandate"] = "intent_mandate"
    version: Literal["1"] = "1"
    id: str
    trace_id: str
    user_id: str
    natural_language_ka: str
    constraints: Constraints
    hitl_policy: HitlPolicy = HitlPolicy()
    human_present: bool = True
    status: Literal["pending_user", "active"]
    approved_by: ApprovedBy | None = None
    created_at: datetime
    expires_at: datetime
    signature: Signature | None = None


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


class Shipping(_Strict):
    amount: Money
    eta: date
    city: str


class CartMandate(_Strict):
    type: Literal["cart_mandate"] = "cart_mandate"
    version: Literal["1"] = "1"
    id: str
    trace_id: str
    intent_id: str
    intent_hash: str
    merchant: MerchantRef
    quote: QuoteRef
    items: list[CartItem] = Field(min_length=1)
    shipping: Shipping
    total: Money
    human_approval_id: str | None = None
    created_at: datetime
    expires_at: datetime
    signature: Signature | None = None


# ---------- Payment ----------

class Payee(_Strict):
    merchant_id: str
    name_ka: str


class PaymentMethod(_Strict):
    provider: Literal["tbc_checkout", "mock"] = "tbc_checkout"
    pre_auth: bool = True


class PaymentMandate(_Strict):
    type: Literal["payment_mandate"] = "payment_mandate"
    version: Literal["1"] = "1"
    id: str
    trace_id: str
    cart_id: str
    cart_hash: str
    payee: Payee
    amount: Money
    payment_method: PaymentMethod = PaymentMethod()
    firewall_decision_id: str
    human_approval_id: str | None = None
    created_at: datetime
    expires_at: datetime
    signature: Signature | None = None


# ---------- მოთხოვნები / პასუხები (API) ----------

class QuoteItem(_Strict):
    sku: str
    quantity: int = Field(ge=1)
    size: str | None = None
    unit_price: Money


class QuoteShipping(_Strict):
    amount: Money
    city: str


class Quote(_Strict):
    """მაღაზიის create_quote-ის პასუხი (contracts/quote.json)."""
    quote_id: str
    merchant_id: str
    items: list[QuoteItem] = Field(min_length=1)
    shipping: QuoteShipping
    total: Money
    delivery_eta: date
    expires_at: datetime
    quote_hash: str | None = None


class ProductInfo(_Strict):
    """პროდუქტის ის ველები, რაც კალათაში იწერება (get_product-იდან)."""
    sku: str
    title_ka: str
    category: str


class ProposeIntentRequest(_Strict):
    natural_language_ka: str = Field(min_length=1, max_length=2000)
    constraints: Constraints
    hitl_policy: HitlPolicy = HitlPolicy()
    user_id: str = "u_demo"
    trace_id: str | None = None
    ttl_hours: int = Field(default=24, ge=1, le=72)


class ApproveIntentRequest(_Strict):
    method: Literal["ui_click", "voice", "test"] = "ui_click"


class CartRequest(_Strict):
    intent_id: str
    merchant: MerchantRef
    quote: Quote
    products: list[ProductInfo] = Field(min_length=1)


class Reason(_Strict):
    code: str
    severity: Literal["low", "medium", "high"]
    detail_ka: str


class CartResult(_Strict):
    status: Literal["signed", "needs_human", "rejected"]
    cart_id: str | None = None
    cart: CartMandate | None = None
    reasons: list[Reason] = []


class HumanCartDecision(_Strict):
    choice: Literal["approve", "reject"]


class PaymentRequest(_Strict):
    cart_id: str
    firewall_decision_id: str
    payment_method: PaymentMethod = PaymentMethod()


class VerifyRequest(_Strict):
    """ერთი მანდატი (mandate) ან ჯაჭვი (intent + cart [+ payment])."""
    mandate: dict | None = None
    intent: dict | None = None
    cart: dict | None = None
    payment: dict | None = None


class VerifyError(_Strict):
    code: str
    mandate_id: str | None = None
    detail: str


class VerifyResult(_Strict):
    valid: bool
    errors: list[VerifyError] = []
