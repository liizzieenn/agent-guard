"""„ყველაფერი" (ანრის my-store/) ჩვენი აგენტისთვის: MCP connector, რომელიც მაღაზიის საჯარო API-ს მიმართავს.

მაღაზია ცალკე პროგრამაა თავისი ბაზით, პარამეტრებით და ანგარიშებით. connector მას ისე ესაუბრება, როგორც
ნებისმიერი მყიდველის ბრაუზერი: GET /api/products, POST /api/cart/quote. შეკვეთა და გადახდა აქ არ ხდება:
ამას payment adapter აკეთებს Firewall-ის allow-ის შემდეგ (payment_adapter/store_checkout.py).

აგენტისთვის ინსტრუმენტები ისეთივეა, როგორც mock-მაღაზიებისა (merchants/server.py): search_products,
get_product, create_quote, get_quote. sku = "MS-<პროდუქტის id>".

account: მომხმარებლის მაღაზიის სესიის ტოკენი (ui/store_accounts.py). მას აგენტის კოდი ამატებს და არა LLM,
რომ ფასი ამ მომხმარებლისთვის დაითვალოს (მაგ. გამომწერის აქციები). get_quote ფასს მაღაზიაში თავიდან ამოწმებს:
თუ შეიცვალა, ახალ შეთავაზებას აბრუნებს ახალი quote_hash-ით და Firewall PRICE_CHANGED-ს დაინახავს.

გაშვება: python -m merchants.my_store   (პორტი 8104, მაღაზია: MY_STORE_URL, ნაგულისხმევად http://127.0.0.1:8000)
"""
import re
from datetime import timedelta
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

from common.clock import iso, utcnow
from common.config import env
from common.crypto import sha256_hash
from common.http import HttpClient
from common.merchants import MERCHANTS, payment_methods, site_url

STORE = "store_main"
SESSION_COOKIE = "store_session"  # my-store/server/security.py
DELIVERY_DAYS = 2  # თუ მაღაზიამ ვადა არ დააბრუნა (ძველი ვერსია); ჩვეულებრივ delivery_days მაღაზიის ადმინიდან მოდის
QUOTE_TTL = timedelta(minutes=15)
# მაღაზიის კატეგორიები → მანდატის კატეგორია (Firewall მას მიზნის კატეგორიას ადარებს)
CATEGORIES = {"ტექნიკა": "electronics", "ტანსაცმელი": "clothing", "აქსესუარები": "accessories",
              "საკანცელარიო": "stationery"}


class StoreError(Exception):
    """მაღაზია მიუწვდომელია ან უარი თქვა."""


def sku_of(product_id: int) -> str:
    return f"MS-{product_id}"


def product_id_of(sku: str) -> int:
    m = re.fullmatch(r"MS-(\d+)", sku or "")
    if not m:
        raise ValueError(f"unknown sku {sku}")
    return int(m.group(1))


def category_of(category_ka: str) -> str:
    return CATEGORIES.get(category_ka, "other")


def _gel(minor: int) -> dict:
    return {"amount_minor": int(minor), "currency": "GEL"}


def build_my_store(site: HttpClient | None = None) -> MCPServer:
    """site: მაღაზიის HTTP კლიენტი (ტესტებში TestClient). ნაგულისხმევად MY_STORE_URL."""
    site = site or httpx.Client(base_url=site_url(STORE), timeout=5.0)
    name = MERCHANTS[STORE]["name_ka"]
    mcp = MCPServer(name="agent-guard-store-main", instructions=f"Georgian store {name} (store_main), real API.")
    quotes: dict[str, dict] = {}   # quote_id → {"quote", "items", "account"}

    def call(method: str, url: str, account: str | None = None, **kw) -> Any:
        headers = {"Cookie": f"{SESSION_COOKIE}={account}"} if account else None
        try:
            r = site.request(method, url, headers=headers, **kw)
        except httpx.HTTPError as exc:
            raise StoreError(f"მაღაზია მიუწვდომელია ({type(exc).__name__})") from None
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text[:200]
            raise StoreError(f"მაღაზიამ უარი თქვა ({r.status_code}): {detail}")
        return r.json()

    def product(p: dict, days: int = DELIVERY_DAYS) -> dict:
        promo = p.get("promotion")
        promotions = [{"id": f"SP-{promo['id']}", "kind": promo.get("kind", ""),
                       "title_ka": f"{promo.get('title', '')} ({promo.get('label', '')})".strip()}] if promo else []
        return {"sku": sku_of(p["id"]), "title_ka": p["name"], "category": category_of(p["category"]),
                "category_ka": p["category"], "price": _gel(p["price_minor"]), "sizes": [],
                "delivery_days": days, "description_ka": p.get("description") or "",
                "merchant_id": STORE, "payment_methods": payment_methods(STORE), "promotions": promotions,
                "url": f"{site_url(STORE)}/#product-{p['id']}"}

    def products(account: str | None = None) -> list[dict]:
        data = call("GET", "/api/products", account)
        days = data.get("delivery_days", DELIVERY_DAYS)
        return [product(p, days) for p in data["products"] if p.get("is_active", True)]

    @mcp.tool()
    def search_products(query_ka: str, category: str | None = None, size: str | None = None,
                        max_price_minor: int | None = None, limit: int = 10) -> list[dict]:
        """მაღაზიის კატალოგში ძებნა (სახელით, აღწერით, კატეგორიით). Search the store's catalog."""
        all_ = [p for p in products()
                if (not category or category in (p["category"], p["category_ka"]))
                and (max_price_minor is None or p["price"]["amount_minor"] <= max_price_minor)]
        words = [w for w in re.split(r"\W+", query_ka.lower()) if len(w) > 2]
        hits = [p for p in all_ if any(w[:5] in f"{p['title_ka']} {p['description_ka']} {p['category_ka']}".lower()
                                       for w in words)]
        return (hits or all_)[:limit]  # ვერაფერი იპოვა: მთელი კატალოგი, აგენტი თვითონ აირჩევს

    @mcp.tool()
    def get_product(sku: str) -> dict:
        """პროდუქტის სრული ინფორმაცია. Full product details."""
        pid = product_id_of(sku)
        for p in products():
            if p["sku"] == sku_of(pid):
                return p
        raise ValueError(f"unknown sku {sku}")

    def build_quote(qid: str, items: list[dict], city: str, account: str | None, created: Any) -> dict:
        body = {"items": [{"product_id": product_id_of(i["sku"]), "quantity": int(i.get("quantity", 1))}
                          for i in items]}
        q = call("POST", "/api/cart/quote", account, json=body)
        catalog = {p["sku"]: p for p in products(account)}
        lines, discounts = [], []
        for line in q["lines"]:
            sku = sku_of(line["product_id"])
            lines.append({"sku": sku, "title_ka": line["name"], "category": catalog.get(sku, {}).get("category", "other"),
                          "quantity": line["quantity"], "size": None, "unit_price": _gel(line["unit_price_minor"])})
            if line["discount_minor"]:
                discounts.append({"promo_id": f"SP-{line['product_id']}",
                                  "title_ka": line.get("promotion_title") or "აქცია",
                                  "amount": _gel(line["discount_minor"])})
        if env("PAYMENT_MODE", "").strip() == "solana":  # devnet მიმღები quote-ში: Firewall მას რეესტრს ადარებს
            sol = call("GET", "/api/solana")
            if sol.get("enabled"):
                for line in lines:
                    line["payee_wallet"] = sol["wallet"]
        out = {"quote_id": qid, "merchant_id": STORE, "items": lines,
               "shipping": {"amount": _gel(q["delivery_fee_minor"]), "city": city},
               "discounts": discounts, "total": _gel(q["total_minor"]),
               "delivery_eta": iso((created + timedelta(days=q.get("delivery_days", DELIVERY_DAYS)))
                                   .replace(hour=20, minute=0, second=0)),
               "expires_at": iso(created + QUOTE_TTL), "payment_methods": payment_methods(STORE)}
        out["quote_hash"] = sha256_hash(out)
        return out

    @mcp.tool()
    def create_quote(items: list[dict], city: str = "თბილისი", account: str | None = None) -> dict:
        """ფასის შეთავაზება მაღაზიიდან (15 წუთი). items: [{sku, quantity}]. account: მომხმარებლის სესია."""
        now = utcnow()
        qid = f"q_main_{len(quotes) + 1}_{int(now.timestamp())}"
        q = build_quote(qid, items, city, account, now)
        quotes[qid] = {"quote": q, "items": items, "account": account, "created": now}
        return q

    @mcp.tool()
    def membership_info(account: str | None = None, items: list[dict] | None = None) -> dict:
        """⭐ გამოწერის პირობები და მომხმარებლის სტატუსი; items-ზე: რამდენს დაზოგავდა გამოწერით.
        Membership plan, the user's status and savings on the given items."""
        sub = call("GET", "/api/subscription", account)
        plan, delivery = sub["subscription"], sub["delivery"]
        out = {"enabled": plan["enabled"], "price": _gel(plan["price_minor"]), "period": "month",
               "benefits_ka": ["უფასო მიტანა ყველა შეკვეთაზე", "⭐ ფასდაკლებები მხოლოდ გამომწერებისთვის"],
               "is_member": plan["is_member"], "status": plan["status"], "auto_renew": plan.get("auto_renew"),
               "member_until": plan.get("current_period_end"), "saved_so_far": _gel(plan.get("saved_minor") or 0),
               "delivery_fee": _gel(delivery["fee_minor"]), "subscribe_url": f"{site_url(STORE)}/account.html#subscription"}
        if items:
            body = {"items": [{"product_id": product_id_of(i["sku"]), "quantity": int(i.get("quantity", 1))}
                              for i in items]}
            out["savings_on_items"] = _gel(call("POST", "/api/cart/quote", account, json=body)["member_savings_minor"])
        return out

    @mcp.tool()
    def get_quote(quote_id: str) -> dict:
        """შეთავაზება id-ით (Mandate service, Firewall). ფასი მაღაზიაში თავიდან მოწმდება."""
        if quote_id not in quotes:
            raise ValueError(f"unknown quote {quote_id}")
        saved = quotes[quote_id]
        try:
            fresh = build_quote(quote_id, saved["items"], saved["quote"]["shipping"]["city"], saved["account"],
                                saved["created"])
        except StoreError:
            return saved["quote"]  # მაღაზია არ პასუხობს: შენახული; გადახდისას adapter მაინც შეამოწმებს ჯამს
        return saved["quote"] if fresh["quote_hash"] == saved["quote"]["quote_hash"] else fresh

    return mcp


if __name__ == "__main__":
    build_my_store().run(transport="streamable-http", port=MERCHANTS[STORE]["port"])
