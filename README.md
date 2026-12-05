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
Shopping Agent (agent/) ──MCP──► მაღაზია A :8101 / მაღაზია B :8102 (merchants/)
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
| `mandate/` | Intent/Cart/Payment მანდატები, ხელმოწერა, ჯაჭვის შემოწმება | ✅ მზადაა, ტესტებით |
| `common/` | კანონიკური JSON, HMAC, ID-ები, შეცდომის ფორმა | ✅ |
| `contracts/` | კომპონენტებს შორის JSON მაგალითები (ერთადერთი წყარო) | ✅ v0.1 |
| `firewall/` | Agent Firewall (inspect / decide / HITL / payment events / audit) | ✅ v0.2, ტესტებით |
| `merchants/` | ორი mock ქართული მაღაზია MCP-ზე | 🚧 სტაბი |
| `payment_adapter/` | TBC Checkout ადაპტერი, `TBC_MODE=mock\|sandbox` | 🚧 სტაბი |
| `audit/` | hash-chain audit log | 🚧 სტაბი |
| `agent/` | აგენტი: Claude tool-use ციკლი ფრეიმვორკის გარეშე, MCP კლიენტი, HITL პაუზები | ✅ v0.1, ტესტებით |
| `ui/` | Streamlit UI: ჩატი, დასტურის ბარათები, Firewall-ის ჟურნალი | ✅ v0.1, ტესტით |

## მანდატები (mandate/)

AP2-ის იდეაზე დაფუძნებული სამი დოკუმენტი, თითოეული HMAC-SHA256-ით ხელმოწერილი
(ხელმოწერა კანონიკურ JSON-ზე, `signature` ველის გარეშე):

1. **Intent** — მომხმარებლის მიზანი და შეზღუდვები (კატეგორია, ლიმიტი, მაღაზიები, ვადა). ხელს ვაწერთ
   მხოლოდ მომხმარებლის დასტურის შემდეგ.
2. **Cart** — კონკრეტული კალათა მაღაზიის შეთავაზებიდან. იქმნება მხოლოდ Intent-ის ფარგლებში;
   `cart.intent_hash = sha256(intent)`. ლიმიტის ≤20%-ით გადაჭარბება ან დაგვიანებული მიწოდება → `needs_human`.
3. **Payment** — გადახდის ნებართვა ხელმოწერილ კალათაზე, Firewall-ის გადაწყვეტილების ID-ით;
   `payment.cart_hash = sha256(cart)`, ვადა 12 წუთი.

დამატებითი დაცვა: ერთ Intent-ზე ერთი გადახდა, ერთ Cart-ზე ერთი Payment mandate, გაუქმება (revoke)
ნებისმიერ დროს, ნებისმიერი ველის შეცვლა ხელმოწერას ამსხვრევს.

| მეთოდი | გზა | აღწერა |
|---|---|---|
| POST | `/mandates/intents` | მიზნის შეთავაზება (`pending_user`) |
| POST | `/mandates/intents/{id}/approve` | მომხმარებლის დასტური → ხელმოწერა |
| POST | `/mandates/intents/{id}/revoke` | გაუქმება |
| POST | `/mandates/carts` | კალათა quote-იდან → `signed` / `needs_human` / `rejected` |
| POST | `/mandates/carts/{id}/human` | `{"choice": "approve" \| "reject"}` |
| POST | `/mandates/payments` | Payment mandate |
| POST | `/mandates/verify` | ერთი მანდატის ან ჯაჭვის შემოწმება |
| GET | `/mandates/{id}` | მანდატი და მისი მდგომარეობა |

შეცდომის კოდები ემთხვევა Firewall-ის წესებს: `MANDATE_SIGNATURE_INVALID`, `MANDATE_EXPIRED`,
`CHAIN_MISMATCH`, `MERCHANT_NOT_ALLOWED`, `CATEGORY_NOT_ALLOWED`, `QUANTITY_EXCEEDED`, `OVER_BUDGET`,
`DELIVERY_LATE`, `DUPLICATE_PAYMENT` და სხვ.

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
python -m merchants.server store_a                  # MCP: http://127.0.0.1:8101/mcp
python -m merchants.server store_b                  # MCP: http://127.0.0.1:8102/mcp
python -m streamlit run ui/app.py
python -m agent.cli                                 # აგენტი ტერმინალში (საჭიროა ANTHROPIC_API_KEY)
```

## რეალური vs mock

| ნაწილი | დემოში |
|---|---|
| მაღაზიები | mock (გამოგონილი ქართული მაღაზიები, MCP — რეალური პროტოკოლი) |
| გადახდა | `TBC_MODE=mock` ნაგულისხმევად; `sandbox` TBC-ის სატესტო გარემოსთვის |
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
