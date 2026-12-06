# Full web demo (separate from the Vercel catalog)

Vercel hosts only the public catalog demo. The full Agent Guard web app needs
the Streamlit runtime, persistent SQLite files, and its store, policy, mandate,
payment and audit services. This candidate runs the web and store on a dedicated
Docker host, with HTTPS provided by Caddy. It does not migrate the developer's
local databases, environment files or keys.

1. Provision a dedicated host with Docker Engine and Compose and point separate
   agent and store hostnames at it. Do not use a production payment environment.
2. Store `AGENT_PUBLIC_HOST`, `STORE_PUBLIC_HOST`, `DELIVERY_PUBLIC_HOST`,
   `CRYPTO_PUBLIC_HOST`, a dedicated
   `ANTHROPIC_API_KEY`, and unique random values for `MANDATE_HMAC_KEY`,
   `FIREWALL_HMAC_KEY`, `ADAPTER_HMAC_KEY`, `SERVICE_TOKEN`, and `UI_TOKEN`
   in a private file **outside the checkout**. Require at least 32 characters
   per internal secret. Set `AGENT_DEMO_USER` and `AGENT_DEMO_PASSWORD_HASH`
   (use Caddy’s hash-password command). Keep the hash single-quoted in the env
   file so Compose does not expand it. Never paste keys into a chat or push them to Git.
3. From the repository root, run:

   ```bash
   docker compose --env-file /secure/agent-guard-demo.env -f deploy/full-demo.compose.yaml up -d --build
   ```

Only HTTPS/HTTP edge ports are published. The full web and storefront are exposed
at different hostnames. The Agent UI is restricted to invited demo testers; the policy, internal MCP and payment APIs are not.
Store admin routes are blocked at the public edge. The candidate deliberately
enables **mock card only** and keeps the existing local-only Devnet restriction.
Chqara (delivery, port 8012) and Crypto Shop (port 8011) run in the same container
on their own hostnames: set `DELIVERY_PUBLIC_HOST` and `CRYPTO_PUBLIC_HOST` (all four
hostnames must differ). Chqara admin routes are blocked at the edge like the store's.
Only the Agent UI is behind the demo password; the three sites are public.

Verify with new demo-only accounts: open both HTTPS hosts, connect the store,
search for a thermos, confirm the final quote, pay with the mock card, and
request a refund. Verify the app can reconnect after a restart without losing
its SQLite data before publishing a plugin checkout link. In-flight permits
and internal event logs may still be lost on restart. Keep the Vercel catalog
read-only until the complete hosted checkout is verified.
