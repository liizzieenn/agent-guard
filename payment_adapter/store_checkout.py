"""შეკვეთა და გადახდა ნამდვილ მაღაზიაში („ყველაფერი", my-store/): მხოლოდ Firewall-ის allow-ისა და Payment მანდატის შემდეგ.

ნაკადი ისეთივეა, როგორც ადამიანი-მყიდველისა მაღაზიის საიტზე:
  1. POST /api/orders (მომხმარებლის მაღაზიის სესიით): ნივთები კალათის მანდატიდან, მიმღები და მისამართი მიზნიდან
  2. მაღაზიის ჯამი ≤ Payment მანდატის თანხა, თორემ შეკვეთა უქმდება და არაფერს ვიხდით (fail-closed)
  3. ბარათით: მაღაზიის ბანკის გვერდზე (payment_url) ბარათის მონაცემები → GET /api/orders/{id} → payment_status
     კურიერთან: payment_method=cash, შეკვეთა მაშინვე ფორმდება

ბარათის მონაცემები მხოლოდ ამ ზარში გადის: არც ბაზაში, არც ლოგში, არც აუდიტში (მხოლოდ ბოლო 4 ციფრი).
mock რეჟიმი: მაღაზიის სატესტო ბანკი (my-store/server/api_payments.py). ნამდვილ TBC-ზე ბარათს ბანკის გვერდზე
მომხმარებელი თავად შეიყვანდა.
"""
import re
from dataclasses import dataclass
from typing import Any

import httpx

from common.http import HttpClient

SESSION_COOKIE = "store_session"  # my-store/server/security.py
CITY_PREFIX = re.compile(r"^(ქ\.|ქალაქი)\s*")


class CheckoutError(Exception):
    def __init__(self, code: str, message_ka: str):
        super().__init__(message_ka)
        self.code, self.message_ka = code, message_ka


@dataclass
class StoreOrder:
    order_id: int
    number: str
    total_minor: int
    payment_status: str   # pending | paid | failed | not_required …
    payment_url: str | None
    solana: dict | None = None


def product_id(sku: str) -> int:
    m = re.fullmatch(r"MS-(\d+)", sku or "")
    if not m:
        raise CheckoutError("UNKNOWN_SKU", f"ნივთი {sku} ამ მაღაზიისა არ არის")
    return int(m.group(1))


def split_street(address_ka: str) -> tuple[str, str]:
    """„ვაჟა-ფშაველას 12, ბ. 5" → ("ვაჟა-ფშაველას", "12, ბ. 5"). ნომრის გარეშე: ("…", "-")."""
    m = re.match(r"^(.*?)[\s,]+(\d+.*)$", address_ka.strip())
    if m and len(m.group(1).strip(" ,")) >= 2:
        return m.group(1).strip(" ,"), m.group(2).strip()[:20]
    return address_ka.strip(), "-"


def last4(card: dict) -> str:
    return re.sub(r"\D", "", str(card.get("number", "")))[-4:]


class StoreCheckout:
    def __init__(self, site: HttpClient):
        self.site = site

    def _call(self, method: str, url: str, account: str, **kw) -> Any:
        try:
            r = self.site.request(method, url, headers={"Cookie": f"{SESSION_COOKIE}={account}"}, **kw)
        except httpx.HTTPError as exc:
            raise CheckoutError("STORE_UNAVAILABLE", f"მაღაზია მიუწვდომელია ({type(exc).__name__})") from None
        if r.status_code == 401:
            raise CheckoutError("STORE_LOGIN_EXPIRED", "მაღაზიის ანგარიშის სესია ამოიწურა. დააკავშირეთ ხელახლა.")
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text[:200]
            raise CheckoutError("STORE_REJECTED", f"მაღაზიამ შეკვეთა არ მიიღო: {detail}")
        return r

    @staticmethod
    def _order(body: dict, payment_url: str | None = None) -> StoreOrder:
        o = body["order"]
        return StoreOrder(order_id=o["id"], number=str(o["number"]), total_minor=o["total_minor"],
                          payment_status=o["payment_status"], payment_url=payment_url,
                          solana=o.get("solana"))

    def place_order(self, account: str, cart: dict, ship_to: dict, method: str, *, payer: str | None = None) -> StoreOrder:
        """method: card | cash | solana (isolated devnet)."""
        street, house = split_street(ship_to.get("address_ka") or "")
        body = {"items": [{"product_id": product_id(i["sku"]), "quantity": i["quantity"]} for i in cart["items"]],
                "contact": {"name": ship_to.get("recipient_ka") or "", "phone": ship_to.get("phone") or ""},
                "address": {"city": CITY_PREFIX.sub("", ship_to.get("city") or ""), "street": street,
                            "house_number": house, "details": (ship_to.get("note_ka") or "")[:300]},
                "payment_method": method}
        if payer is not None:
            body["expected_solana_payer"] = payer
        data = self._call("POST", "/api/orders", account, json=body).json()
        if method == "card" and not data.get("payment_url"):
            raise CheckoutError("STORE_PAYMENT_UNAVAILABLE", data.get("payment_error") or "მაღაზიის ბანკი არ პასუხობს")
        return self._order(data, data.get("payment_url"))

    def verify_solana(self, account: str, order_id: int, signature: str) -> StoreOrder:
        try:
            raw = self._call("POST", f"/api/orders/{order_id}/solana", account,
                             json={"signature": signature}).json()
        except CheckoutError:
            # If the first confirmation succeeded but its response was lost, read the same order.
            raw = self._call("GET", f"/api/orders/{order_id}", account).json()
        return self._order(raw)

    def cancel(self, account: str, order: StoreOrder) -> None:
        try:
            self._call("POST", f"/api/orders/{order.order_id}/cancel", account)
        except CheckoutError:
            pass  # გადაუხდელი შეკვეთა მაღაზიაში „გადახდის მოლოდინში" რჩება; ფული არ ჩამოჭრილა

    def pay_card(self, account: str, order: StoreOrder, card: dict) -> StoreOrder:
        """ბარათი მაღაზიის ბანკის გვერდზე → შეკვეთის სტატუსი მაღაზიიდან (ბანკის პასუხს მაღაზია თვითონ ამოწმებს)."""
        if not order.payment_url:
            raise CheckoutError("STORE_PAYMENT_UNAVAILABLE", "მაღაზიამ გადახდის გვერდი არ მოგვცა")
        path = httpx.URL(order.payment_url).path
        form = {"action": "approve", "card_number": str(card.get("number", "")),
                "card_expiry": str(card.get("expiry", "")), "card_cvc": str(card.get("cvc", "")),
                "card_holder": str(card.get("holder", ""))}
        try:
            r = self.site.request("POST", path, data=form, follow_redirects=False)
        except httpx.HTTPError as exc:
            raise CheckoutError("STORE_UNAVAILABLE", f"ბანკის გვერდი მიუწვდომელია ({type(exc).__name__})") from None
        if r.status_code == 400:  # ბარათის მონაცემები არასწორია (ფორმატი)
            raise CheckoutError("CARD_INVALID", "ბარათის მონაცემები არასწორია. შეამოწმეთ ნომერი, ვადა და CVC.")
        if r.status_code >= 400 and r.status_code not in (303,):
            raise CheckoutError("STORE_PAYMENT_UNAVAILABLE", f"ბანკის გვერდმა უარი თქვა ({r.status_code})")
        return self._order(self._call("GET", f"/api/orders/{order.order_id}", account).json())


# ---------------- თანხის დაბრუნება (მაღაზიის წესებით) ----------------

CANCELLABLE = ("awaiting_payment", "new", "confirmed")  # my-store/server/orders.py USER_CANCELLABLE
REASONS_KA = {"size_mismatch": "ზომა არ მოერგო", "late_delivery": "მიწოდება დააგვიანდა",
              "damaged": "ნივთი დაზიანებულია", "not_as_described": "ნივთი აღწერას არ შეესაბამება",
              "changed_mind": "გადავიფიქრე"}


@dataclass
class StoreRefund:
    status: str          # refunded (მაშინვე დაბრუნდა) | refund_requested (მაღაზია განიხილავს)
    refunded_minor: int  # რამდენი დაბრუნდა მაშინვე
    note_ka: str


def refund(checkout: "StoreCheckout", account: str, order_id: int, amount_minor: int, reason_code: str,
           *, cancel_only: bool = False) -> StoreRefund:
    """გაგზავნამდე: შეკვეთის გაუქმება (ბარათზე მაშინვე ბრუნდება). მიღების შემდეგ: დაბრუნების მოთხოვნა მაღაზიას."""
    order = checkout._call("GET", f"/api/orders/{order_id}", account).json()["order"]
    left = order["total_minor"] - order["refunded_minor"]
    if order["status"] in CANCELLABLE:
        if amount_minor != left:
            raise CheckoutError("REFUND_PARTIAL_BEFORE_DELIVERY", "გაგზავნამდე შეკვეთა მხოლოდ მთლიანად უქმდება. "
                                "ნაწილობრივი დაბრუნება ნივთის მიღების შემდეგ შეიძლება.")
        after = checkout._call("POST", f"/api/orders/{order_id}/cancel", account).json()["order"]
        if after.get("id") != order_id or after.get("status") != "cancelled":
            raise CheckoutError("CANCEL_UNVERIFIED", "მაღაზიამ გაუქმება არ დაადასტურა.")
        return StoreRefund("refunded", after["refunded_minor"] - order["refunded_minor"],
                           "შეკვეთა გაუქმდა, თანხა ბარათზე ბრუნდება ბანკის წესით.")
    if cancel_only:
        raise CheckoutError("CANCEL_NOT_ALLOWED", "მაღაზიაში ამ შეკვეთის გაუქმება აღარ შეიძლება. არაფერი შეცვლილა.")
    if order["status"] == "delivered":
        if not order.get("can_request_refund"):
            raise CheckoutError("REFUND_NOT_ALLOWED", "მაღაზია ამ შეკვეთაზე დაბრუნების მოთხოვნას აღარ იღებს "
                                "(ვადა გავიდა ან მოთხოვნა უკვე განიხილება).")
        items = [{"item_id": i["id"], "quantity": i["quantity"] - i["refunded_quantity"]}
                 for i in order["items"] if i["quantity"] > i["refunded_quantity"]]
        if amount_minor != left:
            raise CheckoutError("REFUND_PARTIAL_NOT_SUPPORTED", "ამ მაღაზიაში ნაწილობრივ დაბრუნებას ნივთებით "
                                "ითხოვენ: მოითხოვეთ სრული დაბრუნება ან მიმართეთ მაღაზიას.")
        checkout._call("POST", f"/api/orders/{order_id}/refund-requests", account,
                       json={"reason": REASONS_KA.get(reason_code, "დაბრუნების მოთხოვნა"), "items": items})
        return StoreRefund("refund_requested", 0, "მოთხოვნა მაღაზიას გაეგზავნა. მაღაზია განიხილავს და, "
                           "თანხმობისას, ნივთების ღირებულება ბარათზე დაბრუნდება (მიტანის საფასური არა).")
    raise CheckoutError("REFUND_NOT_YET", "შეკვეთა გზაშია: დაბრუნების მოთხოვნა ნივთის მიღების შემდეგ შეიძლება.")
