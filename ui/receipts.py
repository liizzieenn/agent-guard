"""Display completed orders at the turn that produced them, not beside later actions."""
from copy import deepcopy
import re

from agent.loop import Session
from ui.format import ORDER_DONE

RECEIPT_STATUSES = ORDER_DONE | {"partially_refunded", "refunded", "refund_requested", "cancelled"}


def receipt_key(payment: dict | None) -> str | None:
    if not payment or payment.get("status") not in RECEIPT_STATUSES:
        return None
    for field in ("payment_id", "cart_id", "order_id"):
        if payment.get(field):
            return f"{field}:{payment[field]}"
    return None


def _legacy_anchor(messages: list[tuple[str, str]]) -> int:
    for index, (role, text) in enumerate(messages, 1):
        if role == "assistant" and re.search(
            r"გადახდა (?:წარმატებით |წარმატებულად )?(?:დასრულდა|შესრულდა|წარმატებულია)|გადახდილია|"
            r"შეკვეთა (?:№\w+ )?გაფორმდა|"
            r"შეკვეთა (?:წარმატებით )?(?:დადასტურდა|შესრულდა)|ნაყიდია|შევიძინე|შევუკვეთე",
            text,
        ) and not re.search(r"არ (?:გაფორმდა|შესრულდა|დასრულდა|გადახდილა|შევიძინე|შევუკვეთე)", text):
            return index
    return len(messages)


def receipt_rows(s: Session, messages: list[tuple[str, str]]) -> list[dict]:
    """Overlay current payment status onto its fixed historical position."""
    rows = list(s.receipts)
    p = s.payment or {}
    key = receipt_key(p)
    if not key:
        return rows
    cart = s.carts.get(p.get("cart_id", "")) or {}
    existing = next((row for row in rows if row["key"] == key), None)
    row = {
        "key": key, "after": existing["after"] if existing else _legacy_anchor(messages),
        "payment": {k: p[k] for k in ("payment_id", "cart_id", "order_id", "status", "amount", "refunded_total")
                    if k in p},
        "cart": {k: cart[k] for k in ("items", "discounts", "merchant", "shipping") if k in cart},
        "method": (((s.intent or {}).get("constraints") or {}).get("payment_method")
                   if not existing else existing["method"]),
    }
    provider = p.get("provider") or {}
    if provider.get("chain"):
        row["payment"]["provider"] = {"chain": provider["chain"]}
    if existing:
        row["cart"] = row["cart"] or existing["cart"]
        rows[rows.index(existing)] = row
    else:
        rows.append(row)
    return rows


def remember_receipt(s: Session, messages: list[tuple[str, str]], *, previous_key: str | None = None,
                     new_turn: bool = False) -> None:
    key = receipt_key(s.payment)
    if key is None:
        return
    rows = receipt_rows(s, messages)
    if new_turn and key != previous_key and all(row["key"] != key for row in s.receipts):
        rows[-1]["after"] = len(messages)
    s.receipts = deepcopy(rows)
