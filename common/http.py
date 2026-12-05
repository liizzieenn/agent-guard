"""HTTP კლიენტის მინიმალური ტიპი: httpx.Client და ტესტებში Starlette-ის TestClient (httpx2-ზეა)."""
from typing import Any, Protocol


class HttpClient(Protocol):
    def get(self, *args: Any, **kwargs: Any) -> Any: ...

    def post(self, *args: Any, **kwargs: Any) -> Any: ...

    def request(self, *args: Any, **kwargs: Any) -> Any: ...
