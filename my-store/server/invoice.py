"""შეკვეთის ინვოისი: დასაბეჭდი HTML გვერდი (ბრაუზერიდან „ბეჭდვა → PDF-ად შენახვა“)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from typing import Optional

TBILISI = timezone(timedelta(hours=4))

PAYMENT_METHODS = {"cash": "ნაღდი ფული კურიერთან", "card": "ბარათით ონლაინ (TBC)",
                   "solana": "Solana devnet (სატესტო ქსელი)"}
PAYMENT_STATUSES = {
    "unpaid": "გადასახდელია მიტანისას",
    "pending": "გადახდა მიმდინარეობს",
    "paid": "გადახდილია",
    "failed": "გადახდა ვერ შესრულდა",
    "partially_refunded": "გადახდილია, ნაწილობრივ დაბრუნდა",
    "refunded": "თანხა დაბრუნდა",
}


def money(minor: int) -> str:
    sign = "−" if minor < 0 else ""
    minor = abs(minor)
    return f"{sign}{minor // 100},{minor % 100:02d} ₾"


def local_date(iso: Optional[str], with_time: bool = False) -> str:
    if not iso:
        return "—"
    moment = datetime.fromisoformat(iso)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(TBILISI).strftime("%d.%m.%Y %H:%M" if with_time else "%d.%m.%Y")


def _stamp(order: dict) -> tuple:
    if order["status"] == "cancelled":
        return "გაუქმებულია", "void"
    if order["payment_status"] in ("paid", "partially_refunded", "refunded"):
        return "გადახდილია", "paid"
    return "გადასახდელია", "due"


def _lines(*parts: str) -> str:
    return "".join(f"<div>{escape(part)}</div>" for part in parts if part)


def render_order_invoice(order: dict, store: dict, account: Optional[dict]) -> str:
    address = order["address"]
    address_line = ", ".join(part for part in (
        address.get("city"), " ".join(p for p in (address.get("street"), address.get("house_number")) if p),
    ) if part)
    seller = _lines(
        store.get("seller_tax_id") and f"ს/კ: {store['seller_tax_id']}",
        store.get("seller_address"),
        store.get("seller_phone") and f"ტელ: {store['seller_phone']}",
        store.get("seller_email"),
        store.get("seller_bank") and f"ბანკი: {store['seller_bank']}",
        store.get("seller_iban") and f"IBAN: {store['seller_iban']}",
    )
    buyer = _lines(
        order["customer"]["phone"] and f"ტელ: {order['customer']['phone']}",
        account and account.get("email"),
        address_line and f"მისამართი: {address_line}",
        address.get("details"),
    )

    rows = []
    for index, item in enumerate(order["items"], 1):
        promo = f'<div class="note">{escape(item["promotion_title"])}</div>' if item.get("promotion_title") else ""
        returned = (f'<div class="note">დაბრუნდა: {item["refunded_quantity"]} ც.</div>'
                    if item.get("refunded_quantity") else "")
        rows.append(f"""
        <tr>
          <td>{index}</td>
          <td>{escape(item["name"])}{promo}{returned}</td>
          <td class="num">{item["quantity"]}</td>
          <td class="num">{money(item["unit_price_minor"])}</td>
          <td class="num">{money(-item["discount_minor"]) if item["discount_minor"] else "—"}</td>
          <td class="num">{money(item["total_minor"])}</td>
        </tr>""")

    delivery = (money(order["delivery_fee_minor"]) if order["delivery_fee_minor"]
                else "უფასო" + (" (გამომწერი)" if order.get("member_order") else ""))
    totals = [("ჯამი", money(order["subtotal_minor"]))]
    if order["discount_minor"]:
        totals.append(("ფასდაკლება", money(-order["discount_minor"])))
    totals.append(("მიტანა", delivery))
    totals_html = "".join(f"<tr><th>{escape(label)}</th><td>{escape(value)}</td></tr>" for label, value in totals)
    totals_html += f'<tr class="grand"><th>სულ გადასახდელი</th><td>{money(order["total_minor"])}</td></tr>'
    if order.get("refunded_minor"):
        totals_html += (f'<tr><th>დაბრუნებული თანხა</th><td>{money(-order["refunded_minor"])}</td></tr>'
                        f'<tr class="grand"><th>საბოლოოდ გადახდილი</th>'
                        f'<td>{money(order["total_minor"] - order["refunded_minor"])}</td></tr>')

    stamp_text, stamp_class = _stamp(order)
    number = escape(str(order["number"]))
    seller_name = escape(store.get("seller_name") or "მაღაზია")

    return f"""<!DOCTYPE html>
<html lang="ka">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ინვოისი INV-{number}</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22%3E%3Crect width=%22100%22 height=%22100%22 rx=%2224%22 fill=%22%23FF7A00%22/%3E%3C/svg%3E">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #f1f3f5; color: #1d2329; font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  .sheet {{ max-width: 800px; margin: 24px auto; background: #fff; padding: 40px 48px; border-radius: 8px;
           box-shadow: 0 2px 12px rgba(0,0,0,.08); position: relative; }}
  header {{ display: flex; justify-content: space-between; gap: 24px; align-items: flex-start; }}
  h1 {{ margin: 0; font-size: 28px; letter-spacing: .5px; }}
  .meta {{ text-align: right; color: #555; }}
  .meta b {{ color: #1d2329; }}
  .stamp {{ display: inline-block; margin-top: 8px; padding: 3px 12px; border: 2px solid; border-radius: 6px;
           font-weight: 700; text-transform: uppercase; }}
  .stamp.paid {{ color: #1e7b3c; }} .stamp.due {{ color: #b35c00; }} .stamp.void {{ color: #b3261e; }}
  .parties {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin: 32px 0 24px; }}
  .parties h2 {{ font-size: 12px; text-transform: uppercase; color: #777; margin: 0 0 6px; letter-spacing: .5px; }}
  .parties strong {{ font-size: 16px; }}
  table.items {{ width: 100%; border-collapse: collapse; }}
  table.items th {{ text-align: left; font-size: 12px; color: #777; border-bottom: 2px solid #1d2329; padding: 6px 8px; }}
  table.items td {{ border-bottom: 1px solid #e3e6e8; padding: 8px; vertical-align: top; }}
  .num {{ text-align: right; white-space: nowrap; }}
  table.items th.num {{ text-align: right; }}
  .note {{ font-size: 12px; color: #777; }}
  table.totals {{ margin: 16px 0 0 auto; border-collapse: collapse; min-width: 300px; }}
  table.totals th {{ text-align: left; font-weight: 400; color: #555; padding: 4px 8px; }}
  table.totals td {{ text-align: right; padding: 4px 8px; white-space: nowrap; }}
  table.totals tr.grand th, table.totals tr.grand td {{ font-weight: 700; font-size: 16px; border-top: 1px solid #1d2329; }}
  .payment {{ margin-top: 28px; padding-top: 16px; border-top: 1px solid #e3e6e8; color: #555; }}
  .toolbar {{ max-width: 800px; margin: 24px auto 0; display: flex; justify-content: flex-end; gap: 8px; }}
  .toolbar button {{ font: inherit; padding: 8px 16px; border-radius: 6px; border: 0; background: #1d2329; color: #fff; cursor: pointer; }}
  @media (max-width: 600px) {{ .sheet {{ padding: 24px 20px; margin: 0; border-radius: 0; }} .parties {{ grid-template-columns: 1fr; }} }}
  @media print {{
    body {{ background: #fff; }}
    .toolbar {{ display: none; }}
    .sheet {{ box-shadow: none; margin: 0; padding: 0; max-width: none; }}
    @page {{ margin: 16mm; }}
  }}
</style>
</head>
<body>
<div class="toolbar"><button type="button" onclick="window.print()">ბეჭდვა / PDF</button></div>
<main class="sheet">
  <header>
    <div>
      <h1>ინვოისი</h1>
      <div class="stamp {stamp_class}">{stamp_text}</div>
    </div>
    <div class="meta">
      <div>ნომერი: <b>INV-{number}</b></div>
      <div>შეკვეთა: <b>#{number}</b></div>
      <div>თარიღი: <b>{local_date(order["created_at"])}</b></div>
      {f'<div>მიტანილია: <b>{local_date(order["delivered_at"])}</b></div>' if order.get("delivered_at") else ""}
    </div>
  </header>

  <section class="parties">
    <div><h2>გამყიდველი</h2><strong>{seller_name}</strong>{seller}</div>
    <div><h2>მყიდველი</h2><strong>{escape(order["customer"]["name"] or "")}</strong>{buyer}</div>
  </section>

  <table class="items">
    <thead><tr><th>#</th><th>დასახელება</th><th class="num">რაოდ.</th><th class="num">ერთეულის ფასი</th>
      <th class="num">ფასდაკლება</th><th class="num">თანხა</th></tr></thead>
    <tbody>{"".join(rows)}</tbody>
  </table>

  <table class="totals">{totals_html}</table>

  <div class="payment">
    გადახდის მეთოდი: <b>{escape(PAYMENT_METHODS.get(order["payment_method"], order["payment_method"]))}</b> ·
    სტატუსი: <b>{escape(PAYMENT_STATUSES.get(order["payment_status"], order["payment_status"]))}</b>
  </div>
</main>
</body>
</html>"""
