# Agent Guard: session summary (handover)

Hackathon: GAIA, 5–6 Dec 2026. Repo: https://github.com/liizzieenn/agent-guard, branch **`mandate-v0.2`**. Latest commit: `d74bf4d`.
Speak with the user (Otar) in **Georgian**.

## Team rules (must follow)
- Commit and push **only when Otar says so** ("ატვირთე"), and **only to `mandate-v0.2`**. Never push to `main` or `magazia`.
- `.env` (contains ANTHROPIC_API_KEY) must never be committed or printed. `data/` is gitignored.
- Before a new feature: send a short plan (which files, what changes) and wait for OK. Otar sends feedback in batches.
- Split code cleanly across files for the other developers, and always say which folder and file a change is in.
- Claude never types passwords (no real or test account logins in the browser).
- Lizi's (`claude/project-thread-*`, then `main`) and Anri's (`magazia`) work is merged into `mandate-v0.2` with merge commits. Merging `main` into `mandate-v0.2` was approved once; ask Otar before doing it again.

## Team
- **Otar:** UI, auth, stores, addresses, store integration, refund (done).
- **Lizi:** Firewall injection detector; price change re-confirmation, payment method, promotions (done, merged).
- **Anri:** `my-store/` ("ყველაფერი"), a separate real online store, plus payment adapter v0.2 (TBC sandbox and refunds).

## What exists now
1. **UI** (Streamlit :8501, `ui/`)
   - Registration, persistent login (cookie `ag_session`), chat history and mandates in SQLite (`ui/db.py`, schema v3).
2. **Trusted stores**
   - Files: `ui/stores.py` and the registry `common/merchants.py`.
   - The agent can find stores (`discover_stores`) and suggest one (`suggest_store`). Only the user adds a store to the trusted list.
3. **Addresses** (`ui/addresses.py`, `ui/components/address.py`)
   - Saved after an intent is confirmed.
   - On the next purchase the agent offers the saved address (`offer_saved_address`, shown as a UI card).
   - "მისამართის შეცვლა" (change address) works until payment: the old intent and cart are revoked, the hold is released (`/holds/{id}/release`), and a new intent needs approval.
   - Edit and delete are on the account page.
4. **Lizi's features**
   - Price change: `PRICE_REQUOTED`.
   - Payment method: `card_prepaid`, `card_on_delivery`, `cash_on_delivery`.
   - Bundle promotions: `offer_bundle`.
5. **Anri's store "ყველაფერი"** (`my-store/`, port 8000, its own DB and accounts, plus admin, subscriptions and invoices)
   - It is the **main demo store**. It runs separately and shares nothing with us; our AI buys there through its public API.
   - `merchants/my_store.py`: MCP connector on :8104 (search, quote, live re-quote). SKU format is `MS-<id>`. Categories: electronics, clothing, accessories, stationery, other.
   - Registry entry `store_main`: `checkout="merchant"`, `needs_account=True`. The mandate's funding mode is `merchant_checkout` (no hold from us).
   - **Accounts:** the user registers in the store and links it on our "ანგარიში" page (`ui/store_accounts.py`, `ui/components/store_link.py`).
     - The password goes to the store only once. We store only the store session, encrypted (Fernet; key `AG_SECRET_KEY` or `data/store_accounts.key`).
     - The LLM never sees it. Without a linked account the agent does not buy there (`needs_login`).
   - **Card**
     - When payment is due, the agent pauses with pending `card` and the card form appears (`ui/components/card_form.py`).
     - Card data lives only in memory and goes `Session.card` → adapter → store's mock bank page (`payment_adapter/store_checkout.py`).
     - Card numbers typed in chat are masked (`common/redact.py`).
     - Test cards: `4111 1111 1111 1111` is approved; `4000 0000 0000 0002` is declined.
     - If the store's total exceeds the mandate, the order is cancelled (fail-closed). Cash on delivery also works.
   - The only change in Anri's code: card fields and checks on the mock bank page (`my-store/server/api_payments.py`).
6. **Payment adapter** is Anri's v0.2. Our additions:
   - `on_delivery`;
   - `/holds/{id}/release`;
   - `reason_codes`;
   - store checkout;
   - store refund.
7. **Lizi's `main`** (merged, commit `4e3bb7f`): Firewall A15/B13, Solana devnet rail (`PAYMENT_MODE=solana`, needs `solders`), catalog, refund tool, landing page.
8. **Refund in "ყველაფერი"** (commit `d74bf4d`, `payment_adapter/store_checkout.py` `refund()`, called from `/refunds` in `payment_adapter/api.py` after the Firewall allows)
   - Before shipping (`awaiting_payment`, `new`, `confirmed`): the order is cancelled and the full amount returns to the card at once (status `refunded`). Partial refund is refused (`REFUND_PARTIAL_BEFORE_DELIVERY`).
   - After delivery (within 14 days): a refund request goes to the store for all unrefunded items (status `refund_requested`). The store admin approves; the delivery fee is not refunded. Partial refund is refused (`REFUND_PARTIAL_NOT_SUPPORTED`).
   - While the order is on its way: `REFUND_NOT_YET`. Over-refund is blocked by the Firewall (`REFUND_OVER_CAPTURED`).
   - The agent passes the store session (`checkout={"account":...}`); the UI shows "დაბრუნება მოთხოვნილია".

## Running and checks
- `scripts/run_all.sh` (Windows: `run_all.ps1`) starts everything, including my-store and the connector.
- Tests: `pytest` gives 345 passed; `cd my-store && pytest` gives 35 passed. `pyright` is clean on the new code.
- Old ruff warnings in Lizi's and Anri's files were left as they are.

## Next
- Nothing is in progress. Possible extras (from the feature list Otar gave earlier); each needs a plan and Otar's OK first:
  - personal preferences (size, brands, budget);
  - a store comparison card;
  - a firewall rule for fake discounts;
  - a browser extension (search only).
- Before a live demo, restart `scripts/run_all.sh` (running services may have old code).
