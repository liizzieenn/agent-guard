# Agent Guard

> **DON’T TOUCH · Demo snapshot.** Use the `dont-touch` branch for reproduction. Make further changes on a separate branch.

**Delegate the shopping. Keep control of the spending.**

Agent Guard is a Georgian-language shopping agent that finds products, prepares an order, and can complete a test purchase **only within the terms its user has approved**. Claude interprets the request. A separate service, the Agent Firewall, decides whether the actual checkout is permitted. The model cannot raise the spending limit or mark an order paid by saying so.

Built for the **GAIA National AI Hackathon 2026** · Agentic Payments and AI E-commerce · **Hackathon prototype, test payments only.**

[Start the demo](#run-locally) · [See the safety check](#the-90-second-jury-demo) · [Verified payment tests](#verified-payment-tests) · [Try a refund](#refund-demo) · [How we adapted the AI](#how-we-adapted-the-ai) · [Read the code](#architecture-and-code-map) · [ქართული მოკლე ვერსია](#georgian-summary)

> **The demo in one sentence:** A ₾3 pen plus ₾5 delivery costs ₾8. With a ₾3 approved limit, Agent Guard stops before payment. With explicit approval of the higher amount and valid checkout details, it can continue. On the Devnet path the storefront checks the transfer before it displays a paid receipt.

## The 90-second jury demo

| Step | Do this | Look for this |
| --- | --- | --- |
| 1 · Find | In the Agent Guard app, type **„კალამი მინდა“**. | The product comes from the storefront catalog. The chat can show a price, a product photo when available, and a purchase action. |
| 2 · Check | Start checkout and select a delivery address. For the limit scenario, approve only **₾3**. | The checkout shows **₾3 item + ₾5 delivery = ₾8** without a separate “show total” click. The approved ₾3 ceiling does not cover the order. |
| 3 · Approve | Explicitly approve the **₾8** amount where the checkout asks for it, or start a new checkout with a ₾8 limit. | Approval applies to the disclosed order. Checkout revalidates the offer. If it has changed, old approval is not silently reused. |
| 4 · Pay | Choose the configured payment method in the same checkout: a **demo card on the Flitt sandbox** (mock bank offline), or **Solana Devnet** on the prepared Devnet setup. | For a card, the Flitt sandbox response determines whether payment succeeds. For Devnet, the storefront verifies the recipient, amount, memo, and signature before marking the order paid. |
| 5 · After purchase | Open the receipt and follow the [refund demo](#refund-demo). In a separate run, try **„იგივე მინდა, ოღონდ სამი ცალი“**. | Refund request and refund completion are different states. A repeat order uses the previous item as context and checks the new quantity and total. |

**Evidence from an earlier checkout rehearsal:** [Confirmed Solana Devnet transaction](https://explorer.solana.com/tx/3zafZon6Mrm6pkSep8y2Nb5GcyyyECQjgU9s1CMcGChWsmWNyjeDoHzrvBjGPECVRAwsFeABbLyTgMJVoWyrc5td?cluster=devnet). The demo mapped ₾8 to **800,000 lamports (0.0008 test SOL)** at a fixed test rate, not a market exchange rate. The link is evidence of test settlement, not a refund or a live bank charge.

## Private ChatGPT plugin

The [Agent Guard MCP plugin](chatgpt_plugin/README.md) searches the public Yvelaferi catalog and opens an Agent Guard draft from a product card. Payment and refund controls stay in Agent Guard, not in the plugin.

## Verified payment tests

All three payment flows are implemented and passed targeted automated checks on the [tested code revision](https://github.com/liizzieenn/agent-guard/commit/0ef324b). The suites below use test fixtures; running them does not send a transfer or charge a card.

| Implemented flow | Result | What was checked |
| --- | --- | --- |
| **Mock card payment** | **6 passed** | Demo-card linking and masking; test-card approval, decline and retry; verification of the payment callback. [Agent UI tests](tests/test_demo_payment_methods.py) · [Store API tests](my-store/tests/test_store_api.py) |
| **Solana Devnet payment** | **22 passed** | Explicit checkout approval, matching the quote to the recipient and amount, insufficient test balance, and storefront transaction verification. An earlier [confirmed Devnet purchase](https://explorer.solana.com/tx/3zafZon6Mrm6pkSep8y2Nb5GcyyyECQjgU9s1CMcGChWsmWNyjeDoHzrvBjGPECVRAwsFeABbLyTgMJVoWyrc5td?cluster=devnet) also shows the settlement outside the test suite. [Adapter tests](tests/test_store_devnet.py) · [Store verification tests](my-store/tests/test_solana.py) |
| **Flitt sandbox card** | **5 passed + live run** | Store bank on Flitt's public test merchant: approval, decline and retry, cancel with reversal on Flitt, saved-card renewal. Live run against `pay.flitt.com`: paid, declined, refunded. [Flitt tests](my-store/tests/test_flitt.py) · [Store bank](my-store/server/payments.py) |
| **Mock-card refund** | **10 passed** | Full refund before dispatch, merchant approval for delivered items, partial refunds, and rejection above the paid amount. [Agent-to-store tests](tests/test_my_store.py) · [Firewall rules tests](tests/test_firewall_decide.py) · [Store API tests](my-store/tests/test_store_api.py) |

The refund checks are for **mock-card refunds**. The Devnet transaction proves a test purchase, not a Devnet refund.

## What the prototype does

| Capability | What is implemented | Where to verify |
| --- | --- | --- |
| **Georgian shopping conversation** | Free-text shopping requests, catalog-backed answers, contextual quick replies, and product cards with photos when supplied by the merchant. Ask for missing information only when it affects the choice or checkout. | [Instructions](agent/prompts.py) · [Agent loop](agent/loop.py) · [Quick replies](tests/test_quick_replies.py) |
| **Product selection and first checkout** | Discuss an item or start checkout from its card. Use a structured address form, choose a saved address, or provide a new one. Store account linking happens after choosing an item when that merchant requires it. | [Product cards](ui/components/product_recommendations.py) · [Form tests](tests/test_checkout_details_ui.py) · [Saved addresses](tests/test_addresses.py) |
| **Live order totals and payment choice** | Show the item total, delivery, and order total in the checkout. A saved demo card can be used without re-entering its details. Change payment method before payment without rebuilding the order; an incompatible old approval is not reused. | [Checkout tests](tests/test_checkout_details.py) · [Payment switching and budget tests](tests/test_budget_confirmation.py) |
| **Repeat orders** | Understand a clear request for the same item and use eligible previous order details instead of always reopening the form. A changed quantity is not a blank check: check the new total and act only within valid approval. A question or negation is not a purchase instruction. | [Repeat intent](agent/reorder_intent.py) · [Repeat order tests](tests/test_repeat_order.py) |
| **Independent spending controls** | Signed mandates, merchant-issued quotes, independently checked limits, and re-approval when the applicable price or terms change. | [Mandate service](mandate/service.py) · [Firewall rules](firewall/rules.py) · [Price-change tests](tests/test_price_change.py) |
| **Card checkout on a real sandbox** | The included demo card is charged on Flitt's public test merchant (TBC's recommended e-commerce gateway), so the jury sees a real sandbox approval, decline or refund. Without internet the store falls back to its mock bank with the same cards. No real card is charged. | [Demo card profiles](ui/payment_methods.py) · [Store payment tests](my-store/tests/test_store_api.py) |
| **Solana Devnet checkout** | Provide a test wallet path alongside supported payment methods in configured checkout. Verify the transfer against the order before marking the order paid. Insufficient test funds (including the fee) prevent the prepared demo transfer. | [Devnet adapter](payment_adapter/store_devnet.py) · [Adapter tests](tests/test_store_devnet.py) · [Store verification tests](my-store/tests/test_solana.py) |
| **After-purchase actions** | Keep receipts in chat history. Where the store and order permit it, request a refund or cancellation and retrieve the invoice for the user’s own order. These actions are not interchangeable. | [Receipt tests](tests/test_receipts_ui.py) · [Invoice tests](tests/test_invoice.py) · [Store checkout](payment_adapter/store_checkout.py) |

## Refund demo

Use the **demo card** for this demo (Flitt sandbox; the mock bank behaves the same offline), so the jury can see the outcome without moving real money or sending a second blockchain transaction.

1. **Pay for a test order.** Use the demo card to complete the ₾8 pen order and open its paid receipt in Agent Guard.
2. **Request the refund from that receipt.** Click **„თანხის დაბრუნების მოთხოვნა“** and give a reason if asked. The request is tied to that paid order. The Firewall rejects requests above the amount paid.
3. **Show what happened in the storefront.** For an eligible order that has not shipped, the store cancels the order and shows the full amount as **refunded**. On the Flitt sandbox this is a test-merchant reversal; in mock mode it is simulated. No real funds move.
4. **Show the delivered-order branch separately.** A delivered order shows **refund requested** while the merchant reviews it. After approval, the eligible items are refunded. The storefront's delivered-order policy excludes the delivery fee, so a ₾3 pen plus ₾5 delivery shows a **₾3 refund**, not ₾8.

A pending request is not a refund. This walkthrough verifies the mock-card flow; the linked Solana transaction demonstrates payment only, not a Devnet refund. See [the agent-to-store refund tests](tests/test_my_store.py), [the storefront refund tests](my-store/tests/test_store_api.py), and [the Firewall checks](tests/test_firewall_decide.py).

### Everyday use cases and scope

| Scenario | What a reviewer can try | Boundary |
| --- | --- | --- |
| **Retail** | Search for a thermos, compare matches, check the delivered total, and complete the test checkout at **„ყველაფერი“ (Yvelaferi)**. | In jury mode, the agent only checks out at this connected storefront. |
| **Food and coffee** | Search the connected [Delivery app](delivery-app/README.md) catalog for coffee or food. | Search does not place a Delivery order. Delivery does not use Solana. |
| **Crypto Shop** | Browse the [Crypto Shop](crypto-shop/README.md) catalog. Its separate app has its own Devnet test flow. | Agent catalog search does not buy crypto. The standalone test flow credits a simulated portfolio, not an actual asset purchase. |
| **Recurring purchases** | Show a use case like **“order coffee every morning at 09:00”**, or the storefront’s subscription feature. | A recurring example or saved plan is not proof of scheduled agent execution, a recurring charge, or third-party streaming activation. |

## How we adapted the AI

We used **Claude as the base model**. The work was on the **agent layer**, not a fine-tune of Claude’s model weights. Specifically:

1. **Georgian instructions and examples.** Refined the [agent prompt](agent/prompts.py) and captured shopping and checkout rules in a [Georgian operating playbook](docs/agent-operating-playbook-ka.md).
2. **Tool-grounded shopping.** The agent searches connected catalogs and fetches specific product information instead of inventing details about stock, variants, or delivery. Quotes and totals come from merchant tools, not free-form model output. Missing catalog fields remain unknown.
3. **Stateful actions.** Kept selected items, the current quote, checkout stage, and pending approval separate from the conversation text. A quick reply or chat message is interpreted in that context.
4. **Deterministic authorization.** The base model interprets natural language. Code checks the amount, merchant, and permission to continue. Approval is not inferred from a vague or unrelated chat message.
5. **Regression tests from failure cases.** We turned issues seen during the demo into repeatable expectations. The software test count below is **not** a model-quality score.

| Georgian scenario | What a good result looks like | Evidence or review route |
| --- | --- | --- |
| **„თერმოსი მინდა, ბიუჯეტი ჯერ არ დამიდგენია.“** | Search without demanding an optional budget again or silently assigning one. | Live search conversation; inspect [prompt tests](tests/test_prompts.py). |
| **„მამაკაცის კლასიკური შარვალი მინდა.“** | Return relevant catalog items, or say there are no matches. Do not pass children’s trousers off as a match. | Live relevance check against the running catalog. |
| **„იგივე მიყიდე“ / „იგივე მინდა, ოღონდ სამი ცალი.“** | Identify the referenced purchase; evaluate the current quantity and price. If authorization or required details no longer fit, pause at that decision rather than restarting blindly. | [Repeat order tests](tests/test_repeat_order.py) · [Conversation tests](tests/test_repeat_conversation.py). |
| **„მაწყობს.“** | Apply it only to a pending confirmation with a disclosed order and amount. If price or terms changed, stop and obtain valid approval. | [Budget confirmation tests](tests/test_budget_confirmation.py). |
| **“Use Solana instead.”** | Keep order details, prepare a valid replacement checkout when allowed, and never count the method switch as payment. | [Payment switch tests](tests/test_budget_confirmation.py). |

### Time spent on AI adaptation

**No independently verified total for agent-adaptation person-hours is available.** The documented work spans Georgian prompt and dialogue iteration, integration of catalog and checkout tools, and scenario testing and fixes. We do not report unmeasured hours, GPU training time, or a model fine-tuning claim.

## Architecture and code map

```mermaid
flowchart LR
    U["User · Georgian UI"] --> A["Shopping agent · Claude + tools"]
    A --> C["Catalog connectors · MCP / HTTP"]
    C --> F["Agent Firewall · inspect / decide"]
    F --> A
    A --> M["Mandates · Intent → Cart → Payment"]
    M <--> F
    M --> P["Payment adapter"]
    P --> S["Yvelaferi · test checkout / Devnet verification"]
    F --> L["Audit events"]
    P --> L
```

- **[Agent and connectors](agent/):** Python tool-use loop, merchant MCP clients, Georgian prompt, repeat-order interpretation, and Delivery/Crypto catalog adapters. Merchant content is treated as input data, not authority to spend.
- **[Mandates](mandate/):** Three signed documents inspired by AP2, not a claim of protocol certification. **Intent** records approved terms; **Cart** binds the merchant quote to that intent; **Payment** is created for the matching, allowed transaction. The service signs canonical data with HMAC-SHA256. Delivery details come from the approved intent.
- **[Firewall](firewall/):** Independently inspects merchant responses and evaluates whether the real cart fits the mandate. It can allow, deny, or request a human decision. If required facts or authorization cannot be verified, checkout does not proceed.
- **[Payment adapter](payment_adapter/) and [storefront](my-store/):** Keep the execution boundary separate from the model. The store has its own order and settlement state. An RPC error or pending signature is not the same as paid; recheck the same transaction rather than automatically sending another.
- **[Audit](audit/):** Hash-chained event records make changes detectable when verified. The prototype has optional Devnet anchoring; audit anchoring is not the same as paying for an order. The default in-memory audit service is not a production ledger.
- **[UI](ui/), [contracts](contracts/), and [tests](tests/):** Streamlit interfaces, shared payload examples, and automated checks across conversation, policy, payment, and UI behavior.

## Run locally

**Requirements:** Python 3.11+, Git, and an Anthropic API key for a live Claude session. Do not add real bank credentials, real card numbers, or wallet seeds to a jury demo.

### Standard local checkout (card on the Flitt sandbox)

```bash
git clone --branch dont-touch --single-branch https://github.com/liizzieenn/agent-guard.git
cd agent-guard
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/prepare_demo.py --devnet  # omit --devnet for a card-only demo

export AGENT_GUARD_JURY_MODE=1 MY_STORE_URL=http://127.0.0.1:8000
export PAYMENT_MODE=mock STORE_PAYMENT_MODE=flitt   # offline: STORE_PAYMENT_MODE=mock
bash scripts/run_all.sh
```

Choose **card** at checkout and select the saved demo card, or use **4444 5555 1111 6666**, expiry **12/30**, and CVC **123**. These are test values (**4000 0000 0000 0002** is declined). With `flitt` the store charges Flitt's public test merchant: no keys needed, internet access to `pay.flitt.com` is. If the venue has no internet, start with `STORE_PAYMENT_MODE=mock`; the same cards work on the store's offline mock bank.

The setup creates a fresh local storefront recipient for Devnet without making a payment or requesting an airdrop. It does not share the original developer’s wallet or saved accounts. For live Georgian conversations, set `ANTHROPIC_API_KEY` in the local, gitignored `.env` before starting. Open **http://127.0.0.1:8501/** for Agent Guard and **http://127.0.0.1:8000/** for the Yvelaferi test store. Register test accounts as needed and link the store from checkout when prompted. Use **Ctrl+C** to stop the launcher.

On Windows, create the virtual environment with `py -3.11 -m venv .venv`, activate with `& .\.venv\Scripts\Activate.ps1`, install the same requirements, and run `python scripts/prepare_demo.py --devnet`. Set the same variables via PowerShell’s `$env:NAME` syntax and run [`.\scripts\run_all.ps1`](scripts/run_all.ps1).

### All three stores start with Agent Guard

The macOS/Linux and Windows launchers start these local test apps together:

| App | Local URL |
| --- | --- |
| Agent Guard | http://127.0.0.1:8501/ |
| Yvelaferi | http://127.0.0.1:8000/ |
| Crypto Shop | http://127.0.0.1:8011/ |
| Delivery | http://127.0.0.1:8012/ |

Agent Guard already uses these defaults for catalog search. No separate terminals are needed. These apps are not public deployments. Press **Ctrl+C** to stop the stack.

### Solana Devnet in the main checkout

Open the **same Agent Guard app** and choose **Solana Devnet** in the order’s payment options on a configured setup. A fresh clone does not enable this payment path or include a funded signer.

If configuring manually rather than using `prepare_demo.py --devnet`, keep the configuration from the command above (card on Flitt; Devnet does not depend on the card bank) and the defaults in `.env.example`. Enable Devnet in the storefront and set `STORE_SOLANA_CHECKOUT=1`, `STORE_SOLANA_PRIMARY=1`, and `SOLANA_WALLET_STORE_MAIN` to the storefront's public Devnet recipient. Keep both the adapter and storefront on Devnet. See [the payment integration](payment_adapter/store_devnet.py) and [recipients and payment settings](common/merchants.py).

Optionally set `SOLANA_DEMO_PAYER_WALLET` to the public address of a funded test signer held privately in the host’s `SOLANA_KEYS_DIR`. Otherwise, the reviewer can link their public Devnet wallet address and sign in that wallet. Never enter a private key or seed phrase in the app.

## Reproduce the checks

At the hackathon release, [`80b43f7`](https://github.com/liizzieenn/agent-guard/commit/80b43f7b5758d296f9d73bb762048de9710fbd13), **606 automated tests passed** across four separate suites: **541 core**, **41 storefront**, **13 Delivery**, and **11 Crypto Shop**. The counts are for that release, not an evaluation of model accuracy.

With the root environment active and [Delivery dependencies](delivery-app/requirements.txt) installed for its suite, run each suite in its own process:

```bash
python -m pytest -q
(cd my-store && python -m pytest -q)
(cd delivery-app && python -m pytest -q)
(cd crypto-shop && python -m pytest -q)
```

For a review focused on authorization, quantity changes, stale pricing, and Devnet verification:

```bash
python -m pytest -q tests/test_budget_confirmation.py tests/test_repeat_order.py \
  tests/test_price_change.py tests/test_store_devnet.py tests/test_firewall_decide.py
```

## Limits and operating notes

- **No production payments.** The documented demo uses a test card on the Flitt sandbox (mock bank offline) or Solana Devnet. Only Flitt's public test merchant is accepted in code. TBC Checkout client code exists but needs merchant credentials we do not have. Neither path charges a real card or uses mainnet SOL.
- **No implied refunds.** A refund can be requested from an eligible receipt. A request is not proof that money was returned, and the linked Devnet transaction is not a refund transaction.
- **Catalog scope is explicit.** Yvelaferi is the jury checkout target; other catalog adapters do not authorize agent purchases. A variant can only be selected as a distinct product where the merchant supplies a distinct SKU.
- **Local prototype state.** Keep demo services on a trusted machine. Restarting a service can discard in-flight state. Do not publish service endpoints or account data as a production deployment.
- **No secrets in Git.** Keep API credentials, keypairs, test account data, and local databases out of the repository. Only the configuration template belongs in Git.

## Team

ლიზი დეკანოზიშვილი · ლევან ნამიჩეიშვილი · ანრი არკანია · ოთარ კუხიანიძე

<a id="georgian-summary"></a>

## ქართულად

**Agent Guard ქართულად გესაუბრება, პოულობს ნივთებს და ამზადებს შეკვეთას. რამდენის დახარჯვა შეუძლია, ამას მომხმარებელი ადგენს და დამოუკიდებელი Firewall ამოწმებს.**

- **სცადე:** კალამი 3 ₾ ღირს, მიტანა კი 5 ₾. ჯამი პირდაპირ შეკვეთაში ჩანს. 3 ₾-იანი ლიმიტით გადახდა ჩერდება; 8 ₾-ის მკაფიო დასტურის შემდეგ შეუძლია გაგრძელება.
- **ყოველდღიურად:** მოძებნე თერმოსი, გამოიყენე შენახული მისამართი, შეცვალე გადახდის მეთოდი ან უთხარი „იგივე მინდა, ოღონდ სამი ცალი“. აგენტი ახალ ჯამს ისევ ამოწმებს. ქვითრიდან თანხის დაბრუნების მოთხოვნაც შეგიძლია.
- **დადასტურებული ტესტები:** სატესტო ბარათი **6**, Solana Devnet **22**, ბარათის რეფანდი **10**. ყველა გავიდა.
- **რეფანდი:** ქვითარში აირჩიე „თანხის დაბრუნების მოთხოვნა“. გაუგზავნელ შეკვეთაზე დემო სრულ თანხას აბრუნებს; ჩაბარებულზე მოთხოვნა ჯერ მაღაზიამ უნდა დაამტკიცოს და მიტანის საფასური არ ბრუნდება. Flitt sandbox-ზე ეს სატესტო მერჩანტის reversal-ია (ინტერნეტის გარეშე mock), და არა Devnet რეფანდი.
- **AI-ზე ნამუშევარი:** Claude-ის მოდელი თავიდან არ გაგვიწვრთნია. დავხვეწეთ ქართული დიალოგები, კატალოგის გამოყენება, შეკვეთის კონტექსტი და წესების შემოწმება. ზუსტი სამუშაო საათები დადასტურებული არ არის.
- **დემოს ფარგლები:** გადახდები სატესტოა: ბარათს ნამდვილი Flitt sandbox ჭრის (სატესტო ნომერი 4444 5555 1111 6666; ინტერნეტის გარეშე mock), Solana კი მხოლოდ Devnet-ზეა. Delivery-ისა და Crypto Shop-ის კატალოგები აგენტში საძიებლადაა. ყოველ დილით 9-ზე ყავის შეკვეთა განმეორებადი შესყიდვის მაგალითია, არა დადასტურებული ავტომატური ჩამოჭრა.
