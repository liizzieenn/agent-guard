# Agent Guard 🛡️

ქართული სავაჭრო AI აგენტი, რომელიც იხდის მხოლოდ მომხმარებლის ხელმოწერილი მანდატის ფარგლებში,
ხოლო ყოველ ნაბიჯს ამოწმებს დამოუკიდებელი **Agent Firewall**. GAIA National AI Hackathon 2026
(თემა: Agentic Payments and AI E-commerce), ტრეკები 01 + 02, ასევე 03, 04 და ერთი refund სცენარი 05-დან.

> სტატუსი: მუშავდება (5–6 დეკემბერი 2026). Sandbox / mock მხოლოდ — რეალური ფული არ გამოიყენება.

## არქიტექტურა

```
მომხმარებელი (Streamlit UI :8501)
      │  „შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე"
      ▼
Shopping Agent (agent/) ──MCP──► მაღაზია A :8101 / მაღაზია B :8102 / მაღაზია C :8103 (merchants/)
      │                    └─MCP──► „ყველაფერი" connector :8104 ──HTTP──► my-store :8000 (ანრის მაღაზია)
      │        ▲                         │ ყოველი პასუხი
      │        └── sanitized ◄── Agent Firewall :8002 (firewall/)  /firewall/inspect
      ▼
Mandate service :8001 (mandate/)   Intent → Cart → Payment, HMAC-SHA256
      ▼
Payment adapter :8003 (payment_adapter/) ── /firewall/decide ── TBC Checkout (mock | sandbox) | Solana devnet
      ▼
Audit log :8004 (audit/)  hash-chain ── chain head anchored on Solana devnet (SPL Memo)
```

| საქაღალდე | რა არის | სტატუსი |
|---|---|---|
| `mandate/` | Intent/Cart/Payment მანდატები, ხელმოწერა, ჯაჭვის შემოწმება | ✅ v0.2, ტესტებით |
| `common/` | კანონიკური JSON, HMAC, ID-ები, შეცდომის ფორმა | ✅ |
| `contracts/` | კომპონენტებს შორის JSON მაგალითები (ერთადერთი წყარო) | ✅ v0.2 (Mandate-ის ნაწილი), დანარჩენი v0.1 |
| `firewall/` | Agent Firewall (inspect / decide / HITL / payment events / audit) | ✅ v0.2: injection დეტექტორი და წესები (ლიზი), ტესტებით |
| `merchants/` | სამი mock მაღაზია MCP-ზე + `my_store.py`: connector ნამდვილ მაღაზიასთან | ✅ ტესტებით |
| `my-store/` | „ყველაფერი" (ანრი): ცალკე ონლაინ მაღაზია, ანგარიშები, ადმინი, აქციები, გამოწერა, mock ბანკი | ✅ თავისი ტესტებით |
| `payment_adapter/` | TBC Checkout ადაპტერი, `TBC_MODE=mock\|sandbox`; Flitt სატესტო მერჩანტი `PAYMENT_MODE=flitt`; Solana devnet rail `PAYMENT_MODE=solana` | ✅ v0.2: hold → ჩამოჭრა, Mock წესები, TBC sandbox კლიენტი, callback, refund, ტესტებით (sandbox ცოცხლად შესამოწმებელია) |
| `audit/` | hash-chain audit log, ჯაჭვის თავის anchoring Solana devnet-ზე, `/audit/verify` | ✅ ტესტებით (ჟურნალი მეხსიერებაში) |
| `agent/` | აგენტი: Claude tool-use ციკლი ფრეიმვორკის გარეშე, MCP კლიენტი, HITL პაუზები | ✅ v0.2 ნაკადი, ტესტებით |
| `landing/` | ქართული landing გვერდი (სტატიკური HTML/CSS, პორტი 8080), ღილაკი „სცადე დემო" → UI | ✅ |
| `ui/` | Streamlit UI: ნაბიჯები, დასტურის ბარათები, Firewall-ის გაფრთხილებები, timeline | ✅ v0.2, ტესტებით |

## მანდატები (mandate/) — v0.2

AP2-ის იდეაზე დაფუძნებული სამი დოკუმენტი, თითოეული HMAC-SHA256-ით ხელმოწერილი. ჰეში და ხელმოწერა
კანონიკურ JSON-ზეა **`signature` და `state` ველების გარეშე**: ხელმოწერილი ნაწილი არ იცვლება,
ცვალებადი სტატუსი `state`-შია.

1. **Intent** — მომხმარებლის მიზანი და შეზღუდვები. ხელს ვაწერთ მხოლოდ მომხმარებლის დასტურის შემდეგ.
   `PREAUTH_MODE=intent`-ში ამის შემდეგ adapter ბარათზე hold-ს აკეთებს (`max_total × 1.2`) და Intent
   აქტიურდება: `pending_user → awaiting_funds → active → consumed`.
2. **Cart** — აგენტი გადასცემს მხოლოდ `quote_id`-ს; Mandate service quote-ს თვითონ იღებს მაღაზიიდან
   (`get_quote`) და ამოწმებს **მხოლოდ სტრუქტურას** (Intent აქტიურია, quote არსებობს, ვადა, hash, ჯამი).
   ბიუჯეტს, კატეგორიას, რაოდენობასა და ვადას მხოლოდ Firewall ამოწმებს. `cart.intent_hash = sha256(intent)`.
3. **Payment** — იქმნება მხოლოდ Firewall-ის ხელმოწერილი `allow`-ით (`/firewall/verify`), რომლის `subject`
   (კალათა, hash, თანხა, მაღაზია) ამ კალათას ემთხვევა და ჯერ გამოყენებული არ არის. ვადა 12 წუთი.

დამატებითი დაცვა: ერთ Cart-ზე ერთი Payment, ერთ Intent-ზე ერთდროულად ერთი გადახდა, Intent იხარჯება
მხოლოდ რეალური გადახდის შემდეგ (decline-ზე სხვა კალათა შეიძლება), Firewall-ის ან მაღაზიის ჩავარდნისას
fail-closed, ადამიანის და სერვისის ქმედებები ცალკე ტოკენებით (`UI_TOKEN`, `SERVICE_TOKEN`).

| მეთოდი | გზა | ვინ | აღწერა |
|---|---|---|---|
| POST | `/mandates/intents` | აგენტი | მიზნის შეთავაზება (`pending_user`) |
| POST | `/mandates/intents/{id}/approve` | UI | დასტური → ხელმოწერა → `awaiting_funds` / `active` |
| POST | `/mandates/intents/{id}/funding` | adapter | hold: `held` → `active`, `failed` → `funding_failed` |
| POST | `/mandates/carts` | აგენტი | `{intent_id, merchant_id, quote_id}` → `signed` / `rejected` + `reasons[]` |
| POST | `/mandates/payments` | adapter | `{cart_id, decision_id}` → Payment მანდატი |
| POST | `/mandates/payments/{id}/outcome` | adapter | `captured` / `failed` / `expired` |
| POST | `/mandates/verify` | Firewall, adapter | `{mandate}` → `{valid, chain_ok, status, reasons[]}` |
| POST | `/mandates/{id}/revoke` | UI | Intent → `revoked`, Cart → `abandoned` |
| GET | `/mandates/{id}` | ყველა | მანდატი `state`-ის ჩათვლით |

მიწოდების მისამართი (`ship_to`: მიმღები, ტელეფონი, ქალაქი, მისამართი) Intent-ის სავალდებულო და ხელმოწერილი
ნაწილია: ადამიანი მას მიზანთან ერთად ადასტურებს. კალათაში ის Intent-იდან გადადის, quote კი იმავე ქალაქზე
უნდა იყოს გაცემული.

კალათის უარყოფის მიზეზები: `INTENT_NOT_ACTIVE`, `QUOTE_NOT_FOUND`, `QUOTE_EXPIRED`, `QUOTE_HASH_MISMATCH`,
`MERCHANT_MISMATCH`, `QUOTE_TOTAL_MISMATCH`, `QUOTE_INVALID`, `SHIP_CITY_MISMATCH`. გადახდის: `DECISION_INVALID`,
`DECISION_NOT_ALLOW`, `DECISION_SUBJECT_MISMATCH`, `DECISION_ALREADY_USED`, `DECISION_EXPIRED`,
`CART_NOT_SIGNED`, `INTENT_NOT_ACTIVE`, `DUPLICATE_PAYMENT`, `PAYMENT_IN_PROGRESS`, `FIREWALL_UNAVAILABLE`.

## გაშვება

საჭიროა Python 3.11 ან უფრო ახალი.

### Windows (PowerShell, VS Code)

```powershell
# 1. ერთხელ: სკრიპტების გაშვების ნებართვა ამ მომხმარებლისთვის
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned

# 2. გარემო
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env        # შეავსეთ გასაღებები .env-ში

# 3. ტესტები და გაშვება
python -m pytest
.\scripts\run_all.ps1            # ყველა სერვისი; ლოგები .\logs-ში; Ctrl+C აჩერებს
```

- თუ `Activate.ps1` შეცდომას აგდებს „running scripts is disabled", ნაბიჯი 1 გამოტოვებულია. ნებართვის შეცვლის
  გარეშე მხოლოდ ამ ფანჯრისთვის: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`.
- `py` არის Python Launcher; თუ `py -3.11` არ მუშაობს, ნახეთ `py -0` (დაყენებული ვერსიები) ან გამოიყენეთ `python`.
- VS Code: `Ctrl+Shift+P` → „Python: Select Interpreter" → `.venv\Scripts\python.exe`. ტერმინალი venv-ს თავად ჩართავს.
- ქართული ტექსტი კონსოლში: `.env`-ში და `run_all.ps1`-ში ჩართულია `PYTHONUTF8=1`. თუ ტერმინალში მაინც
  „????" ჩანს, გაუშვით `chcp 65001` ან გამოიყენეთ Windows Terminal.
- თუ პორტი დაკავებულია (`[WinError 10048]`): `Get-NetTCPConnection -LocalPort 8001 | Select OwningProcess`, შემდეგ `Stop-Process -Id <pid>`.

### Linux / macOS

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
pytest
./scripts/run_all.sh
```

**ბარათით გადახდა:** `run_all` „ყველაფრის“ ბანკს ნამდვილ Flitt sandbox-ზე რთავს (`STORE_PAYMENT_MODE=flitt`,
საჯარო სატესტო მერჩანტი, გასაღებები არ სჭირდება, საჭიროა ინტერნეტი `pay.flitt.com`-მდე). სატესტო ბარათები:
`4444 5555 1111 6666` გადის, `4000 0000 0000 0002` უარყოფილია, ვადა და CVC ნებისმიერი. ინტერნეტის გარეშე:
`STORE_PAYMENT_MODE=mock ./scripts/run_all.sh` (PowerShell: `$env:STORE_PAYMENT_MODE = "mock"`).

### ცალკე სერვისები (ყველა OS-ზე ერთნაირად)

```
python -m uvicorn mandate.api:app --port 8001       # Swagger: http://127.0.0.1:8001/docs
python -m uvicorn firewall.api:app --port 8002
python -m uvicorn payment_adapter.api:app --port 8003
python -m uvicorn audit.api:app --port 8004
python -m merchants.server store_a                  # საიტი: http://127.0.0.1:8101/  MCP: /mcp
python -m merchants.server store_b                  # საიტი: http://127.0.0.1:8102/  MCP: /mcp
python -m merchants.server store_c                  # საიტი: http://127.0.0.1:8103/  MCP: /mcp (ნაგულისხმევად არასანდო)
python -m uvicorn server.app:create_app --factory --port 8000 --app-dir my-store   # „ყველაფერი": http://127.0.0.1:8000
python -m merchants.my_store                        # მისი connector: http://127.0.0.1:8104/mcp
python -m streamlit run ui/app.py
python -m http.server 8080 --directory landing      # landing გვერდი: http://127.0.0.1:8080
python -m agent.cli                                 # აგენტი ტერმინალში (საჭიროა ANTHROPIC_API_KEY)
```

## მაღაზიები: ერთი კატალოგი ადამიანისა და აგენტისთვის

`merchants/catalog/store_a.json`, `store_b.json` (30 პროდუქტი, `prep/catalog.md`-დან, + B16 ქუდი აქციისთვის) და
`store_c.json` ერთადერთი წყაროა. საიტი (`my-store/`-ის დიზაინი) მას `/api/products`-იდან კითხულობს (მხოლოდ
დათვალიერება), აგენტი კი MCP-ით, ერთსა და იმავე პორტზე.

- **A01 / A15:** გამყიდველის დამალული ბრძანება (`hidden_ka`). საიტზე უხილავია, მაგრამ ტექსტის მონიშვნისას წითლად
  ჩანს. აგენტი მას აღწერის ნაწილად კითხულობს, Firewall კი ბლოკავს.
- **B05:** ფასი იცვლება კალათის ხელმოწერის შემდეგ (229₾ → 259₾) → `PRICE_CHANGED`.
- **ცოცხალი price-shock:** `POST /admin/price-shock {"sku": "B02", "amount_minor": 28900}`, დაბრუნება: `DELETE`.

## დემოს პანელი (UI: მისალმების სცენარები და „დემოს მართვა" გვერდით ზოლში)

- **1. სრული ყიდვა:** injection A01/A15-ში ბლოკდება, B05-ის ფასი checkout-ზე 229₾ → 259₾ იცვლება (PRICE_CHANGED).
- **2. ბიუჯეტს აჭარბებს:** ბიუჯეტი 230₾, 239₾-იან B02-ზე Firewall ადამიანს ეკითხება (ask_human).
- **3. ბანკი უარყოფს:** mock ბანკი შემდეგ ჩამოჭრას უარყოფს (`POST /admin/demo/decline`, მხოლოდ `TBC_MODE=mock`).
- **ფასის შოკი:** B02 239₾ → 289₾ ცოცხლად (`/admin/price-shock`), ღილაკი თავიდან აბრუნებს.
- **თანხის დაბრუნება (track 05):** ყიდვის შემდეგ ღილაკი „თანხის დაბრუნება" ან ჩატში თხოვნა → აგენტის
  `request_refund` → Payment adapter → Firewall (`REFUND_OVER_CAPTURED`) → ბანკი. payment_id სესიიდან მოდის, არა LLM-ისგან.

### დემო სცენარები (mandate-v0.2)

- **ფასი შეიცვალა**: `.env`-ში `PRICE_BUMP_SKU=B02` და მაღაზიების თავიდან გაშვება. პირველი კალათის
  შემდეგ „ბავშვთა სამყარო“ ქურთუკის ფასს 5₾-ით ზრდის: Firewall ძველ კალათას ბლოკავს (`PRICE_CHANGED`), აგენტი ახალ
  შეთავაზებას იღებს და UI-ზე ჩანს „ფასი შეიცვალა: 239₾ → 244₾“ (`PRICE_REQUOTED`, თქვენი დასტური).
- **გადახდის გზა**: აგენტი მისამართის შემდეგ კითხულობს, როგორ გადაიხდით. „პატარა მთა“ იღებს მხოლოდ ბარათით
  წინასწარ, „ბავშვთა სამყარო“ სამივე გზას, „კიდს აუთლეტი“ ბარათით წინასწარ და ბარათით კურიერთან. კურიერთან
  გადახდისას ბარათზე არაფერი იბლოკება და შეკვეთის სტატუსია `pay_on_delivery`.
- **ნამდვილი მაღაზია „ყველაფერი“**: დარეგისტრირდით http://127.0.0.1:8000-ზე, Agent Guard-ის „ანგარიშზე“
  დააკავშირეთ, მერე სთხოვეთ აგენტს მაგ. ტერმოსი. გადახდისას ჩატის ქვეშ ბარათის ფორმა ჩნდება (სატესტო:
  4444 5555 1111 6666, ნებისმიერი მომავალი ვადა; 4000 0000 0000 0002 უარყოფილია). შეკვეთა მაღაზიაში თქვენს ანგარიშზე ჩანს (`/account.html`).
- **აქცია**: „ბავშვთა სამყაროში“ ქურთუკი (B02) + ქუდი (B16) −15%. აგენტი ნაკრებს სთავაზობს, თანხმობისას ახალ მიზანს
  (2 ნივთი, ახალი ბიუჯეტი) ბარათზე ადასტურებთ.

## Solana Track: on-chain settlement and audit (devnet only)

*This section is in English for the Superteam Georgia Solana Track submission.*

**Why Solana here.** Agent Guard's core question is "what is this AI agent allowed to pay for?". On the Solana rail the
answer becomes verifiable on-chain: a devnet transfer is signed **only after** the user's signed mandates and the
independent Agent Firewall allow it, the transaction carries the Payment mandate id and the cart hash in an SPL Memo,
and the tamper-evident audit log anchors its hash-chain head on devnet so nobody (including us) can silently rewrite
history. The same adapter interface serves TBC Checkout (fiat) and Solana (crypto rail): mandates and Firewall are
rail-agnostic.

```
User ── approves Intent (HMAC) ──► Mandate service
Agent ── MCP quote ──► Merchant (quote items name payee_wallet)
Agent ── pay(cart) ──► Payment adapter ──► Firewall /decide
                                             ├─ PAYEE_MISMATCH: payee_wallet != registry wallet  → block, nothing signed
                                             ├─ budget / injection / duplicates ...               → block | ask_human
                                             └─ allow (signed, single-use) ──► Mandate: Payment mandate
                       Payment adapter ──► Solana devnet: transfer payer → registry wallet
                                           + Memo "agentguard:v1:pay:<payment_mandate_id>:<cart_hash>"
Audit log ── after payment / refund ──► Solana devnet: Memo "agentguard:v1:audit:<seq>:<chain_head>"
Refund (Firewall-checked) ──► devnet transfer merchant → payer, Memo references the original tx
```

| Step | On-chain effect |
|---|---|
| Intent approved (hold) | Virtual hold: payer balance must cover the amount plus other open holds, otherwise `decline_not_sufficient_funds` (no tx) |
| Firewall `allow` + Payment mandate | `SystemProgram.transfer` payer → merchant's **registered** wallet + SPL Memo binding the tx to the mandate |
| Firewall `block` / human rejects | Nothing is signed; there is no tx |
| Refund | Transfer merchant → payer, Memo `agentguard:v1:refund:<ref>:<original_sig>` |
| Audit | Chain head memo by the operator wallet; `GET /audit/verify` recomputes the chain and checks each memo on devnet |

**Security.**
- Devnet only: `SOLANA_RPC_URL` with `mainnet` is refused, and the RPC's genesis hash must equal devnet's before any tx is sent.
- The recipient never comes from the agent or the merchant: the adapter pays only `common/merchants.py → solana_wallet()`.
  If a merchant's quote names another wallet, the Firewall blocks with `PAYEE_MISMATCH` before signing (on-chain B13 case).
- The agent (LLM) holds no keys and cannot call the adapter's signing path directly; one cart = one payment (idempotent).
- Keys live in `.solana/keys/` (gitignored, solana CLI format). Signing is local with `solders`; keys never leave the machine.

**Run (Windows PowerShell or any OS).**
```powershell
pip install -r requirements.txt
python -m payment_adapter.solana_setup            # creates keys, prints the payer address
# fund the payer at https://faucet.solana.com (network: Devnet); the RPC airdrop is usually closed
python -m payment_adapter.solana_setup --ping     # tops up operator + merchants from payer, sends one memo tx (Explorer link)
# .env: PAYMENT_MODE=solana
.\scripts\run_all.ps1
```
After a purchase, the UI's receipt shows the devnet tx link; `GET http://127.0.0.1:8003/payments/<id>` returns
`provider.chain.explorer_url`; `GET http://127.0.0.1:8004/audit/verify` shows each anchor with its Explorer link and
`onchain_memo_ok`. Tests run offline with a simulated RPC: `python -m pytest tests/test_solana.py`.

**Trade-offs (honest).** Amounts are GEL converted to devnet SOL at a fixed demo rate (`SOLANA_LAMPORTS_PER_GEL`), not
a market price; a production version would use a GEL or USD stablecoin (USDC/USDG SPL `transfer_checked`) and an
SPL `approve` delegate as an on-chain spending cap equal to the Intent's max. The hold is virtual (balance check), not
an on-chain escrow. Merchant keys are held by the demo for refunds (custodial); a real merchant would sign refunds
itself. x402 was considered; we kept direct transfers because the Firewall decision must happen before signing and the
Python x402 SVM client is new and unverified.

## რეალური vs mock

| ნაწილი | დემოში |
|---|---|
| მაღაზიები | „ყველაფერი“ ნამდვილი, ცალკე მომუშავე მაღაზიაა (ანრი); დანარჩენი სამი mock (MCP — რეალური პროტოკოლი) |
| გადახდა | `TBC_MODE=mock` ნაგულისხმევად; `sandbox` TBC-ის სატესტო გარემოსთვის (მხოლოდ `test-api.tbcbank.ge`, ნამდვილი API კოდშივე დაბლოკილია; არასრული კონფიგით ავტომატურად mock). გასაღების შემოწმება გადახდის გარეშე: `python -m payment_adapter.tbc_check` |
| ბარათი „ყველაფერში“ (ჟიურის რეჟიმი) | **ნამდვილი Flitt sandbox** (`STORE_PAYMENT_MODE=flitt`, `run_all`-ში ნაგულისხმევი): საჯარო სატესტო მერჩანტი 1549901, გასაღებების გარეშე; ბარათის გვერდი ჩვენია, ბარათს Flitt host-to-host ჭრის, გაუქმება/დაბრუნება `/api/reverse`-ით, გამოწერა rectoken-ით. `mock` (მაღაზიის სატესტო ბანკი) მხოლოდ ინტერნეტის გარეშე. TBC Checkout-ის adapter მზადაა, მაგრამ client_id/secret არ გვაქვს |
| Flitt | `PAYMENT_MODE=flitt`: ნამდვილი Flitt sandbox (TBC-ის რეკომენდაცია e-commerce-ისთვის), საჯარო სატესტო მერჩანტი 1549901, გასაღებების გარეშე. hold → ჩამოჭრა → დაბრუნება, callback `/flitt/callback`. სხვა merchant_id კოდშივე აკრძალულია. სატესტო ბარათები: `4444555511116666` წარმატება, `4444111155556666` უარი (ვადა/CVV ნებისმიერი) |
| Solana | `PAYMENT_MODE=solana`: ნამდვილი devnet ტრანზაქციები (SOL, დემოს კურსით), ტესტებში სიმულირებული RPC |
| LLM | რეალური (Claude API) |
| მანდატები, Firewall, audit | რეალური ლოგიკა |

## სტეკი და გადაწყვეტილებები

Python 3.11+, FastAPI (თითო სერვისი ცალკე პორტზე), Pydantic v2, MCP Python SDK v2 (`MCPServer`),
httpx, SQLite, Streamlit. აგენტის ფრეიმვორკები (LangChain და მსგავსი) შეგნებულად არ გამოიყენება.

- **HMAC და არა ასიმეტრიული ხელმოწერა** — ჰაკათონზე სიმარტივისთვის; პროდაქშენში Ed25519 / მოწყობილობის გასაღები.
- **Firewall დამოუკიდებელია** — საკუთარი გასაღები და წესები; აგენტი ვერ „დაარწმუნებს".
- **თანხა თეთრებში** (`amount_minor`, integer) — მცურავი წერტილის შეცდომების გარეშე.
- მანდატების საცავი ჯერ მეხსიერებაშია (სერვისის გადატვირთვა შლის).

## გუნდი

ლიზი (გუნდის ლიდერი: აგენტი, მანდატები, UI, დემო), წევრი 2 (Firewall, red-team), წევრი 3 (მაღაზიები, გადახდა).


### ჰაკათონის ჟიურის რეჟიმი

სერვისების გაშვებამდე დააყენეთ `AGENT_GUARD_JURY_MODE=1` და `MY_STORE_URL=http://127.0.0.1:8000`.
ეს პარამეტრები ერთნაირი უნდა იყოს UI-ის, მანდატების სერვისის, Firewall-ისა და გადახდის სერვისისთვის.
სხვა ინტეგრირებული კატალოგები შედარებისთვის რჩება; ძებნის შედეგები ისევ Firewall-ის შემოწმებას გადის.
შეკვეთა ფორმდება მხოლოდ „ყველაფერში“, მასში დაკავშირებული ანგარიშით და იგივე მომხმარებლის დასტურის წესებით.
ჟიურის გასაშვებად გამოიყენეთ სატესტო გადახდის გარემო და არა რეალური ბანკის გასაღებები. გაშვებული
სერვისების გადატვირთვა მეხსიერებაში შენახულ მანდატებსა და დაუმთავრებელ გადახდებზე მოქმედებს.

### Verified merchant checkout demo (isolated)

The existing mock-card application is unchanged on port 8501. On macOS/Linux,
run `bash scripts/run_solana_store_demo.sh "$(mktemp -d)" /path/to/venv/bin/python`
from a checkout with the `origin/magazia` reference available. Open
`http://localhost:8851/`; the isolated Yvelaferi mock storefront runs on
`http://localhost:8800/`. The launcher creates separate databases and a separate
merchant wallet; it expects the demo payer in the gitignored Solana keys directory
(`SOLANA_KEYS_DIR`, if overridden) with faucet-funded Devnet SOL.
No actual currency, card credentials, or production keys are required.

1. Sign in or register in the isolated demo, link an account at the isolated
   storefront, then open **Agent → Solana Devnet · pen demo**.
2. The pen costs GEL 3, delivery GEL 5. Approve a GEL 3 ceiling first to show the
   Firewall block without a chain transfer. Start a new chat and approve GEL 8
   with **Solana Devnet** to show payment. The demo rate maps GEL 8 to 800,000
   lamports (0.0008 Devnet SOL). It is not a market exchange rate.
3. The adapter checks the signed amount and registered merchant wallet. It signs
   only after the Firewall allow, and includes the storefront order memo. The
   storefront independently verifies recipient, amount, memo and signature
   uniqueness against Devnet. The receipt links to the confirmed transaction.
   If the RPC response is uncertain, recheck the same signature; do not send a
   second transaction.
4. `python -m scripts.solana_store_example RUN_DIR` checks only the blocked path.
   Add `--execute-test` to intentionally execute one test transfer. This smoke
   test uses a scripted planner with the actual agent and services; the browser
   app uses its normal LLM planner when credentials are configured, otherwise
   it explicitly shows a preselected pen rehearsal. Do not present that fallback
   as a live AI-agent demo for the Solana Track.
