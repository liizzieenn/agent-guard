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
Payment adapter :8003 (payment_adapter/) ── /firewall/decide ── TBC Checkout (mock | sandbox)
      ▼
Audit log :8004 (audit/)  hash-chain
```

| საქაღალდე | რა არის | სტატუსი |
|---|---|---|
| `mandate/` | Intent/Cart/Payment მანდატები, ხელმოწერა, ჯაჭვის შემოწმება | ✅ v0.2, ტესტებით |
| `common/` | კანონიკური JSON, HMAC, ID-ები, შეცდომის ფორმა | ✅ |
| `contracts/` | კომპონენტებს შორის JSON მაგალითები (ერთადერთი წყარო) | ✅ v0.2 (Mandate-ის ნაწილი), დანარჩენი v0.1 |
| `firewall/` | Agent Firewall (inspect / decide / HITL / payment events / audit) | ✅ v0.2: injection დეტექტორი და წესები (ლიზი), ტესტებით |
| `merchants/` | სამი mock მაღაზია MCP-ზე + `my_store.py`: connector ნამდვილ მაღაზიასთან | ✅ ტესტებით |
| `my-store/` | „ყველაფერი" (ანრი): ცალკე ონლაინ მაღაზია, ანგარიშები, ადმინი, აქციები, გამოწერა, mock ბანკი | ✅ თავისი ტესტებით |
| `payment_adapter/` | TBC Checkout ადაპტერი, `TBC_MODE=mock\|sandbox` | ✅ v0.2: hold → ჩამოჭრა, Mock წესები, TBC sandbox კლიენტი, callback, refund, ტესტებით (sandbox ცოცხლად შესამოწმებელია) |
| `audit/` | hash-chain audit log | 🚧 სტაბი |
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
  4111 1111 1111 1111, ნებისმიერი მომავალი ვადა). შეკვეთა მაღაზიაში თქვენს ანგარიშზე ჩანს (`/account.html`).
- **აქცია**: „ბავშვთა სამყაროში“ ქურთუკი (B02) + ქუდი (B16) −15%. აგენტი ნაკრებს სთავაზობს, თანხმობისას ახალ მიზანს
  (2 ნივთი, ახალი ბიუჯეტი) ბარათზე ადასტურებთ.

## რეალური vs mock

| ნაწილი | დემოში |
|---|---|
| მაღაზიები | „ყველაფერი“ ნამდვილი, ცალკე მომუშავე მაღაზიაა (ანრი); დანარჩენი სამი mock (MCP — რეალური პროტოკოლი) |
| გადახდა | `TBC_MODE=mock` ნაგულისხმევად; `sandbox` TBC-ის სატესტო გარემოსთვის (მხოლოდ `test-api.tbcbank.ge`, ნამდვილი API კოდშივე დაბლოკილია; არასრული კონფიგით ავტომატურად mock). გასაღების შემოწმება გადახდის გარეშე: `python -m payment_adapter.tbc_check` |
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
