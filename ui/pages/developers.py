"""Public developer guide for the Agent Guard catalog connector."""
import os
from urllib.parse import urlsplit

import streamlit as st

from ui.components.frame import frame

HOSTED_DEMO = "https://agent-guard-catalog-vercel.vercel.app/mcp"

GUIDES = (
    ("ChatGPT", "Plugins → მორგებული MCP სერვერის დამატება", "https://developers.openai.com/api/docs/guides/custom-mcp-server"),
    ("Claude", "Plugins → Add custom connector", "https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp"),
    ("Gemini", "Connected Apps, თუ ანგარიშზე ამ ფუნქციაზე წვდომა გაქვს", "https://support.google.com/gemini/answer/17209137"),
)

PYTHON = '''import asyncio
import os
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main():
    async with streamable_http_client(os.environ["AGENT_GUARD_MCP_URL"]) as (reader, writer, _):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            result = await session.call_tool("search_products", {
                "query": "მაჩვენე თერმოსი",
                "max_price_minor": 5000,
                "limit": 3,
            })
            if result.is_error:
                print("კატალოგი მიუწვდომელია")
                return
            for item in (result.structured_content or {}).get("items", []):
                print(item["title"], item["price_minor"] / 100, "GEL", item.get("checkout_url", ""))

asyncio.run(main())'''


def configured_endpoint() -> str | None:
    """Show only an explicitly configured public HTTPS endpoint, never credentials."""
    value = os.getenv("AG_PLUGIN_PUBLIC_URL", "").strip()
    try:
        u = urlsplit(value)
        u.port
        if (u.scheme == "https" and u.hostname and "." in u.hostname
                and u.hostname not in {"localhost", "127.0.0.1"}
                and not u.hostname.endswith((".local", ".localhost"))
                and u.username is None and u.password is None and not u.query and not u.fragment
                and u.path == "/mcp" and not any(c.isspace() or c == chr(92) for c in value)):
            return value
    except ValueError:
        pass
    return None


frame(public=True, workspace=False)
with st.container(key="public_developers"):
    st.page_link("pages/landing.py", label="მთავარ გვერდზე დაბრუნება", icon=":material/arrow_back:")
    st.caption("Agent Guard · Developer Docs")
    st.title("ჩააშენე Agent Guard")
    st.markdown("დაამატე პროდუქტების ძებნა AI ჩატში ან საკუთარ აპში. ერთი MCP სერვერი აბრუნებს კატალოგის ფასს, "
                "ფოტოს (თუ არის) და შეკვეთის გასაგრძელებელ ბმულს.")
    with st.container(border=True):
        st.subheader("MCP მისამართი")
        endpoint = configured_endpoint()
        st.code(endpoint or HOSTED_DEMO, language=None)
        if not endpoint:
            st.caption("Vercel-ზე გაშვებული დემო კატალოგი: ფასები სანიმუშოა, შეკვეთა და გადახდა გამორთულია.")
        with st.expander("ლოკალური გაშვება"):
            st.markdown("გაუშვი Agent Guard და მაღაზია, შემდეგ პროექტის ძირიდან გაუშვი კონექტორი:")
            st.code("python -m chatgpt_plugin.server", language="bash")
            st.code("http://127.0.0.1:8930/mcp", language=None)
            st.caption("ლოკალური მისამართი საკუთარი აპის ტესტისთვისაა. ღრუბლოვან ჩატს სჭირდება დისტანციური HTTPS მისამართი ან მხარდაჭერილი კერძო ტუნელი.")
    st.subheader("აირჩიე სად დააკავშირებ")
    tabs = st.tabs([g[0] for g in GUIDES] + ["საკუთარი აპი"])
    for panel, (name, path, url) in zip(tabs[:3], GUIDES):
        with panel:
            st.markdown(f"**{path}**")
            st.write("დააკავშირე MCP მისამართი, შემდეგ ჩატში სცადე: „მაჩვენე თერმოსი და მისი ფასი“.")
            st.link_button(f"{name} · ოფიციალური ინსტრუქცია", url)
    with tabs[3]:
        st.markdown("დააყენე Python MCP SDK და მიუთითე სერვერის მისამართი ცვლადში `AGENT_GUARD_MCP_URL`.")
        st.code("python -m pip install 'mcp>=2.3,<3'", language="bash")
        st.code(PYTHON, language="python")
    st.subheader("რისი გაკეთება შეუძლია კონექტორს")
    st.markdown("**`search_products`** იღებს საძიებო ტექსტს, არჩევით ფასის ზღვარს თეთრებში და შედეგების რაოდენობას (1–6). "
                "ფასი მიწოდებას არ მოიცავს; საბოლოო თანხა Agent Guard-ში ხელახლა ითვლება.")
    st.info("პლაგინი მხოლოდ კატალოგს კითხულობს. შეკვეთის დადასტურება, გადახდა და რეფანდი Agent Guard-ში რჩება. "
            "არ გაატანო ჩატს ბარათის ნომერი, მაღაზიის პაროლი ან საფულის გასაღები.")
