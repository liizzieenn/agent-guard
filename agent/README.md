# agent/ — Shopping Agent

საკუთარი tool-use ციკლი Claude Messages API-ზე (`claude-opus-5-5`), ფრეიმვორკის გარეშე.

- `loop.py` — `ShoppingAgent` და `Session`. Tools: `propose_intent`, `search_products`, `get_product`,
  `create_quote`, `request_cart_mandate`, `request_payment`.
- `clients.py` — MCP კლიენტი მაღაზიებისთვის და HTTP კლიენტი Mandate/Firewall/Payment-ისთვის.
- `prompts.py` — ქართული system prompt.
- `cli.py` — ტერმინალიდან ცდა: `python -m agent.cli` (საჭიროა `ANTHROPIC_API_KEY` და გაშვებული სერვისები).

დაცვის ფენები აგენტში:
1. მაღაზიის ყოველი პასუხი → `POST /firewall/inspect`; LLM ხედავს მხოლოდ sanitized ტექსტს, დაბლოკილი SKU კალათაში ვერ ხვდება.
2. ფასს LLM ვერ წერს: quote მაღაზიიდან მოდის და `quote_id`-ით იხსნება; კალათას Mandate service ხელს აწერს intent-ის ფარგლებში.
3. დასტურამდე (intent) ძებნაც კი იბლოკება; `needs_human` / `ask_human` ციკლს აჩერებს და UI-ს გადასცემს (`Session.pending`).
4. Claude-ის refusal-ზე ჩართულია server-side fallback (`fallbacks="default"`).
