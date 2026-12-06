"""აქციების გამოყენება და შეკვეთის ფასის დათვლა.

ფასს ყოველთვის სერვერი ითვლის ბაზიდან: ბრაუზერიდან მოსულ ფასს არ ვენდობით.
ერთ ხაზზე (პროდუქტზე) მოქმედებს ერთი აქცია: ის, რომელიც ყველაზე დიდ ფასდაკლებას იძლევა.
members_only აქცია (⭐) მხოლოდ აქტიური გამოწერის მქონე მომხმარებელს ეკუთვნის.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Iterable, List, Optional

from .db import now_iso


@dataclass
class PricedLine:
    product_id: int
    name: str
    unit_price_minor: int
    quantity: int
    discount_minor: int
    promotion_title: Optional[str]

    @property
    def total_minor(self) -> int:
        return self.unit_price_minor * self.quantity - self.discount_minor


def active_promotions(conn: sqlite3.Connection, member: bool = False,
                      members_only: bool = False) -> List[sqlite3.Row]:
    """member=False: მხოლოდ საჯარო აქციები; member=True: საჯარო + გამომწერების;
    members_only=True: მხოლოდ გამომწერების (ბარათზე "⭐ გამომწერებს" ბეიჯისთვის)."""
    now = now_iso()
    audience = "members_only = 1" if members_only else ("1 = 1" if member else "members_only = 0")
    return conn.execute(
        f"SELECT * FROM promotions WHERE is_active = 1 AND {audience}"
        " AND (starts_at IS NULL OR starts_at <= ?) AND (ends_at IS NULL OR ends_at > ?)",
        (now, now)).fetchall()


def promotion_applies(promotion: sqlite3.Row, product: sqlite3.Row) -> bool:
    if promotion["product_id"] is not None:
        return promotion["product_id"] == product["id"]
    if promotion["category"]:
        return promotion["category"] == product["category"]
    return True


def promotion_discount(promotion: sqlite3.Row, unit_price: int, quantity: int) -> int:
    kind = promotion["kind"]
    if kind == "percent":
        return unit_price * quantity * int(promotion["percent"] or 0) // 100
    if kind == "fixed":
        return min(int(promotion["amount_minor"] or 0), unit_price) * quantity
    if kind == "bundle":
        buy, free = int(promotion["buy_quantity"] or 0), int(promotion["free_quantity"] or 0)
        if buy <= 0 or free <= 0:
            return 0
        free_units = (quantity // (buy + free)) * free
        return free_units * unit_price
    return 0


def promotion_label(promotion: sqlite3.Row) -> str:
    """ბეიჯი პროდუქტის ბარათზე: "-20%", "-5 ₾", "2+1"."""
    kind = promotion["kind"]
    if kind == "percent":
        return f"-{promotion['percent']}%"
    if kind == "fixed":
        amount = promotion["amount_minor"] / 100
        return f"-{amount:g} ₾"
    return f"{promotion['buy_quantity']}+{promotion['free_quantity']}"


def best_promotion(promotions: Iterable[sqlite3.Row], product: sqlite3.Row, quantity: int):
    """(აქცია, ფასდაკლება) ან (None, 0)."""
    best, best_discount = None, 0
    for promotion in promotions:
        if not promotion_applies(promotion, product):
            continue
        discount = promotion_discount(promotion, product["price_minor"], quantity)
        if discount > best_discount:
            best, best_discount = promotion, discount
    return best, best_discount


def display_promotion(promotions: Iterable[sqlite3.Row], product: sqlite3.Row):
    """პროდუქტის ბარათისთვის: რომელი აქცია ჩანს და ერთი ცალის ახალი ფასი (bundle-ზე ფასი არ იცვლება)."""
    applicable = [p for p in promotions if promotion_applies(p, product)]
    if not applicable:
        return None
    price_cuts = [p for p in applicable if p["kind"] != "bundle"]
    if price_cuts:
        promotion, discount = best_promotion(price_cuts, product, 1)
        if promotion is not None:
            return {"id": promotion["id"], "title": promotion["title"], "label": promotion_label(promotion),
                    "kind": promotion["kind"], "unit_price_minor": product["price_minor"] - discount,
                    "members_only": bool(promotion["members_only"])}
    bundle = next((p for p in applicable if p["kind"] == "bundle"), None)
    if bundle is None:
        return None
    return {"id": bundle["id"], "title": bundle["title"], "label": promotion_label(bundle),
            "kind": "bundle", "unit_price_minor": product["price_minor"],
            "buy_quantity": bundle["buy_quantity"], "free_quantity": bundle["free_quantity"],
            "members_only": bool(bundle["members_only"])}


class PricingError(ValueError):
    pass


def price_cart(conn: sqlite3.Connection, items: Iterable[dict], member: bool = False) -> List[PricedLine]:
    """items: [{"product_id": 1, "quantity": 2}, ...] -> ფასიანი ხაზები."""
    quantities = {}
    for item in items:
        product_id, quantity = int(item["product_id"]), int(item["quantity"])
        if quantity <= 0:
            continue
        quantities[product_id] = quantities.get(product_id, 0) + quantity
    if not quantities:
        raise PricingError("კალათა ცარიელია.")
    if any(q > 99 for q in quantities.values()):
        raise PricingError("ერთ პროდუქტზე მაქსიმუმ 99 ცალია შესაძლებელი.")

    promotions = active_promotions(conn, member=member)
    lines = []
    for product_id, quantity in quantities.items():
        product = conn.execute(
            "SELECT * FROM products WHERE id = ? AND is_active = 1", (product_id,)).fetchone()
        if product is None:
            raise PricingError("კალათაში არის პროდუქტი, რომელიც აღარ იყიდება. განაახლე გვერდი.")
        if product["stock"] is not None and quantity > product["stock"]:
            raise PricingError(f"„{product['name']}“ მარაგში აღარ არის." if product["stock"] == 0 else
                               f"„{product['name']}“ მარაგში მხოლოდ {product['stock']} ცალია.")
        promotion, discount = best_promotion(promotions, product, quantity)
        lines.append(PricedLine(
            product_id=product["id"], name=product["name"], unit_price_minor=product["price_minor"],
            quantity=quantity, discount_minor=discount,
            promotion_title=(("გამომწერებს: " if promotion["members_only"] else "") + promotion["title"])
            if promotion is not None else None))
    return lines
