# contracts/

კომპონენტებს შორის JSON მაგალითები. წყარო: კონტრაქტების დოკი **v0.2**.
ყველა კომპონენტი ტესტებს ამ ფაილებზე წერს, რომ ერთმანეთს არ დაელოდოს (`tests/test_contracts.py`).

წესები:

- თანხა: `amount_minor` (თეთრი, integer) + `currency`.
- დრო: ISO 8601 UTC, ყველა ველი datetime-ია (`delivery_eta`-ც).
- ქართული ტექსტი: `_ka` ველებში.
- ჰეში და ხელმოწერა: HMAC-SHA256 კანონიკურ JSON-ზე, **`signature` და `state` ველების გარეშე**. ცვალებადი სტატუსი `state`-შია.
- ხელმოწერას მხოლოდ მფლობელი ამოწმებს: მანდატს `POST /mandates/verify`, Firewall-ის გადაწყვეტილებას `POST /firewall/verify`.
- ID-ები ULID პრეფიქსით: `im_ cm_ pm_ fd_ ha_ hd_ ord_ pay_ rf_ rr_ tr_`.

| ფაილი | ვინ აგზავნის → ვინ იღებს | v0.2 |
|---|---|---|
| intent_mandate.json, cart_mandate.json, payment_mandate.json | Mandate service → ყველა | ✅ |
| mandate_cart_request.json, mandate_cart_response.json | აგენტი ↔ Mandate service (`POST /mandates/carts`) | ✅ |
| mandate_funding_request.json | adapter → Mandate service (`POST /mandates/intents/{id}/funding`) | ✅ |
| mandate_payment_request.json | adapter → Mandate service (`POST /mandates/payments`) | ✅ |
| mandate_payment_outcome_request.json | adapter → Mandate service (`POST /mandates/payments/{id}/outcome`) | ✅ |
| mandate_verify_request/response.json | Firewall, adapter ↔ Mandate service (`POST /mandates/verify`) | ✅ |
| quote.json | მაღაზია → Mandate service, Firewall (`get_quote`) | ✅ |
| firewall_decide_request/response.json | adapter ↔ Firewall (`POST /firewall/decide`) | ✅ |
| firewall_human_choice_request.json, firewall_human_decision_response.json | UI ↔ Firewall (`POST /firewall/decisions/{id}/human`) | ✅ |
| firewall_verify_request/response.json | Mandate service, adapter ↔ Firewall (`POST /firewall/verify`) | ✅ |
| payment_response.json | adapter → აგენტი | ✅ |
| mcp_tools_agent_guard.json, mcp_tools_merchant.json | აგენტის და მაღაზიის tool-ები | ✅ |
| firewall_inspect_request/response.json, firewall_rules.json | აგენტის router ↔ Firewall, წესები | v0.1, განახლება: წევრი 2 |
| product.json, mcp_tool_search_products.json | მაღაზია ↔ აგენტი | v0.1, განახლება: წევრი 3 |
| payment_decline.json, tbc_*.json, mock_rules.json, refund_request.json, merchant_payment_event.json | adapter ↔ TBC / მაღაზია | v0.1, განახლება: წევრი 3 |
| audit_event.json, common_error.json | ყველა → Audit, შეცდომის ფორმა | უცვლელი |
