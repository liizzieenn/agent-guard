# Agent Guard: session summary (handover)

Hackathon: GAIA, 5–6 Dec 2026. Repo: https://github.com/liizzieenn/agent-guard, branch **`mandate-v0.2`**. Latest commit: `f102f65`.
Speak with the user (Otar) in **Georgian**.

## Team rules (must follow)
- Commit and push **only when Otar says so** ("ატვირთე"), and **only to `mandate-v0.2`**. Never touch `main` or `magazia`, and never merge with main.
- `.env` (contains ANTHROPIC_API_KEY) must never be committed or printed. `data/` is gitignored.
- Before a new feature: send a short plan (which files, what changes) and wait for OK. Otar sends feedback in batches.
- Split code cleanly across files for the other developers, and always say which folder and file a change is in.
- Claude never types passwords (no real or test account logins in the browser).
- Lizi's (`claude/project-thread-*`) and Anri's (`magazia`) work is merged into `mandate-v0.2` with a merge commit.

## Team
- **Otar:** UI, auth, stores, addresses, store integration; refund is next.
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
   - store checkout.

## Running and checks
- `scripts/run_all.sh` (Windows: `run_all.ps1`) starts everything, including my-store and the connector.
- Tests: `pytest` gives 308 passed; `cd my-store && pytest` gives 35 passed. `pyright` is clean on the new code.
- Old ruff warnings in Lizi's and Anri's files were left as they are.

## Next
1. **Refund** (Otar's item). Anri's adapter has `POST /refunds` (Firewall `decide(action=refund)`), and the store has `/api/orders/{id}/refund-requests` and admin approval.
   - Start with a plan for Otar and wait for his OK.
2. Possible extras (from the feature list Otar gave earlier):
   - personal preferences (size, brands, budget);
   - a store comparison card;
   - a firewall rule for fake discounts;
   - a browser extension (search only).
