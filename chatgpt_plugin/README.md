# Agent Guard · private ChatGPT MCP plugin

User flow: search in Georgian → catalog cards with photos and prices before delivery → open the product in Agent Guard → sign in and explicitly open a draft → existing checkout rules apply. This MVP searches the Yvelaferi retail catalog only. It exposes no accounts, wallet data, orders, checkout mutation, or refund tools.

## Start locally

From the repository root, run the existing Agent Guard stack and Yvelaferi with your local test configuration. With the virtual environment active:

```bash
python -m pip install -r requirements.txt
python -m chatgpt_plugin.server
```

- MCP streamable HTTP: `http://127.0.0.1:8930/mcp`.
- Catalog source: `AG_PLUGIN_STORE_URL` defaults to `http://127.0.0.1:8000` and is restricted to HTTP loopback.
- Product links: `AG_PLUGIN_CHECKOUT_URL` defaults to `http://127.0.0.1:8501`. Use a trusted HTTPS Agent Guard origin for remote testers; a loopback link only opens on the computer running the UI.
- There are no API keys for this read-only MCP endpoint. Keep it on loopback or behind a controlled private tunnel; do not publish local ports or production credentials.

## Connect privately to ChatGPT

1. Create or select a tunnel associated with your ChatGPT workspace in [Platform tunnel settings](https://platform.openai.com/settings/organization/tunnels). Follow the [official Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) for permission requirements and the environment-based runtime key. Do not paste keys into chat or save them in this project.
2. Point the OpenAI tunnel client at the exact MCP URL above, check readiness with `tunnel-client doctor`, and keep it running. Do not tunnel the storefront, Agent Guard UI, or payment endpoints.
3. In ChatGPT web, use **Plugins → Add custom MCP server → Tunnel**, select the same workspace tunnel, and create the private plugin. Prompt it: **„მაჩვენე თერმოსი“**.
4. Expect a product card with the catalog price and a button that opens Agent Guard. Opening the link or the draft does not confirm a purchase. Agent Guard re-reads the merchant data and handles authorization separately. Test only with the existing mock card or Devnet mode.

The plugin's configuration and installation are separate from public listing. This repository does not deploy it publicly. For public distribution, use OpenAI's documented submission and authentication requirements.

## Tests

```bash
python -m pytest -q tests/test_chatgpt_plugin.py
```

## Host the search-only demo on Vercel

This deployment serves the bundled demo catalog, not live prices or checkout. It
does not connect to a shop account, the private Mac server, or payment services.
The staging script copies only the demo assets and the code needed to serve them.

```bash
stage="$(bash scripts/stage_chatgpt_vercel.sh)"
(cd "$stage" && vercel deploy --prod)
```

Check `GET /health` for `checkout: false`. Use the resulting production HTTPS
origin plus `/mcp` in a custom connector. If you attach a custom domain, set
`AG_PLUGIN_VERCEL_HOST` to that hostname on Vercel and redeploy so the MCP
host check accepts it.
