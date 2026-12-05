# contracts/

კომპონენტებს შორის JSON მაგალითები. წყარო: კონტრაქტების დოკი (v0.1).
ყველა კომპონენტი ტესტებს ამ ფაილებზე წერს, რომ ერთმანეთს არ დაელოდოს.

წესები: თანხა `amount_minor` (თეთრი, integer) + `currency`; დრო ISO 8601 UTC;
ქართული ტექსტი `_ka` ველებში; ხელმოწერა HMAC-SHA256 კანონიკურ JSON-ზე (signature ველის გარეშე);
ID-ები ULID პრეფიქსით: im_ cm_ pm_ fd_ ha_ ord_ pay_ rf_ tr_.

| ფაილი | ვინ აგზავნის → ვინ იღებს |
|---|---|
| intent_mandate.json, cart_mandate.json, payment_mandate.json | Mandate service → ყველა |
| firewall_inspect_request/response.json | Agent tool router ↔ Firewall (`POST /firewall/inspect`) |
| firewall_decide_request/response.json | Payment adapter ↔ Firewall (`POST /firewall/decide`) |
| firewall_human_choice_request.json | UI → Firewall (`POST /firewall/decisions/{id}/human`) |
| firewall_rules.json | Firewall-ის წესები |
| product.json, quote.json, mcp_tools_*.json | Merchant MCP ↔ Agent |
| payment_response.json, payment_decline.json | Payment adapter → Agent |
| tbc_create_payment_request.json, tbc_callback_body.json, tbc_status_map.json | Payment adapter ↔ TBC |
| mock_rules.json | Payment adapter mock რეჟიმი |
| refund_request.json | Merchant → Payment adapter (`POST /refunds`) |
| merchant_payment_event.json | Payment adapter → Merchant (`POST /merchant/payment-events`) |
| audit_event.json | ყველა → Audit (`POST /audit/events`) |
| common_error.json | ყველა სერვისის შეცდომის ფორმა |
