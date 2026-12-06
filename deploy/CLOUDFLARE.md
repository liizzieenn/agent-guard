# Cloudflare-ზე გაშვება (Agent Guard + სამი მაღაზია)

ერთი Worker და მის უკან ერთი კონტეინერი (Cloudflare Containers). საჯარო მისამართები:

| მისამართი | რა იხსნება |
|---|---|
| `/` | **Agent Guard** (მთავარი გვერდი) |
| `/yvelaferi/` | „ყველაფერი“ |
| `/chqara/` | „ჩქარა“: მიტანა და ტაქსი |
| `/crypto/` | Crypto Shop |

## ფაილები
- `wrangler.jsonc`: Worker-ისა და კონტეინერის კონფიგურაცია.
- `cloudflare/worker.js`: მოთხოვნები კონტეინერის პორტებზე გადაჰყავს, პირველ მოთხოვნაზე კონტეინერს რთავს.
- `cloudflare/routing.js`: რომელი მისამართი რომელ საიტზე მიდის. ტესტი: `node --test cloudflare/`.
- `Dockerfile.agentguard` → `deploy/run-cloudflare.sh`: კონტეინერში ყველა სერვისი ეშვება.

## Cloudflare-ში ერთხელ გასაკეთებელი
1. **Workers Paid** გეგმა. Containers უფასო გეგმაზე არ მუშაობს.
2. Workers & Pages → **agent-guard1** → Settings → **Build**:
   - რეპოზიტორია `liizzieenn/agent-guard`, production branch `main`;
   - Build command ცარიელი;
   - Deploy command `npx wrangler deploy`.
3. Settings → **Variables and Secrets**. საიდუმლოები, ტიპი „Secret“:
   - `ANTHROPIC_API_KEY`: **სავალდებულოა**. ჯობია ცალკე, დემოსთვის განკუთვნილი გასაღები;
   - არასავალდებულო: `MANDATE_HMAC_KEY`, `FIREWALL_HMAC_KEY`, `ADAPTER_HMAC_KEY`, `SERVICE_TOKEN`, `UI_TOKEN` (≥32 სიმბოლო). თუ არ მიუთითებ, კონტეინერი ყოველ ჩართვაზე შემთხვევითს ქმნის;
   - `STORE_SOLANA_KEY`: Solana Devnet-ით გადახდისთვის. მნიშვნელობა არის მაღაზიის საფულის ფაილის (`my-store/data/solana/store_wallet.json`) მთელი შიგთავსი, ანუ `[12,34,…]`. მხოლოდ Devnet საფულე გამოიყენე. თუ არ მიუთითებ, Solana გამორთულია.
4. Deploy. პირველ მოთხოვნაზე კონტეინერი ~30–60 წამში ირთვება და ამ დროს შეიძლება 503 გამოჩნდეს. გვერდი განაახლე.

## შეზღუდვები (დემო)
- ბაზები კონტეინერის დისკზეა. კონტეინერის გადატვირთვისას ანგარიშები და შეკვეთები იშლება.
- ბარათით გადახდა mock-ია. Solana მხოლოდ Devnet-ზე მუშაობს და მხოლოდ მაშინ, თუ `STORE_SOLANA_KEY` მითითებულია. ფულის ნამდვილი არხები არ მუშაობს.
- „ყველაფრის“ ადმინისთვის მიუთითე secret-ები `STORE_ADMIN_EMAIL` და `STORE_ADMIN_PASSWORD`, „ჩქარას“ ადმინისთვის `CHQARA_ADMIN`.
- `.env` და გასაღებები Git-ში არასდროს.
