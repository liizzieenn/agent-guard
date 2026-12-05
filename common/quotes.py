"""მაღაზიის quote სანდო არხით (MCP get_quote). იყენებს Mandate service (კალათა) და Firewall (ახალი ფასი).

არასოდეს აგენტისგან: ორივე სერვისი quote-ს პირდაპირ მაღაზიიდან იღებს. ტესტებში ჩანაცვლდება ყალბი ობიექტით.
"""
import asyncio
import json
from typing import Any, Protocol

import httpx

TIMEOUT_S = 3.0


class Unavailable(Exception):
    """დამოკიდებულება არ პასუხობს. სერვისი ამ დროს fail-closed მუშაობს."""


class QuoteSource(Protocol):
    def get_quote(self, merchant_id: str, quote_id: str) -> dict | None:
        """მაღაზიის quote ან None, თუ ასეთი არ არსებობს. Unavailable, თუ მაღაზია არ პასუხობს."""
        ...


def _unwrap(structured: Any) -> Any:
    if isinstance(structured, dict) and set(structured) == {"result"}:
        return structured["result"]
    return structured


class McpQuoteSource:
    """get_quote მაღაზიის MCP სერვერიდან. targets: merchant_id → URL (ან ტესტებში MCPServer ობიექტი)."""

    def __init__(self, targets: dict[str, Any], timeout_s: float = TIMEOUT_S):
        self.targets, self.timeout_s = targets, timeout_s

    async def _call(self, merchant_id: str, quote_id: str) -> dict | None:
        from mcp.client.client import Client

        async with Client(self.targets[merchant_id]) as c:
            r = await c.call_tool("get_quote", {"quote_id": quote_id})
        if r.is_error:
            return None
        if r.structured_content is not None:
            return _unwrap(r.structured_content)
        return json.loads("".join(getattr(b, "text", "") for b in r.content))

    def get_quote(self, merchant_id: str, quote_id: str) -> dict | None:
        if merchant_id not in self.targets:
            return None
        try:
            # FastAPI-ის sync endpoint-ი threadpool-ში მუშაობს, იქ event loop არ არის.
            return asyncio.run(asyncio.wait_for(self._call(merchant_id, quote_id), self.timeout_s))
        except (TimeoutError, OSError, httpx.HTTPError) as exc:
            raise Unavailable(f"{merchant_id}: {exc}") from exc
