"""alterlab-playwright-fallback: fetch via AlterLab only when page.goto lands on a block."""

from typing import Any, Awaitable, Optional

import httpx
from unblock_fetch import UnblockResponse
from unblock_fetch import get as fetch_with_fallback
from unblock_fetch import is_blocked

__version__ = "0.1.0"


class FallbackResult:
    """``via`` is ``browser`` (page.goto was served) or ``alterlab`` (re-fetched)."""

    def __init__(
        self, via: str, status_code: int, text: str, url: str, response: Any = None
    ):
        self.via, self.status_code, self.text, self.url = via, status_code, text, url
        self.response = response

    @property
    def ok(self) -> bool:
        return self.status_code < 400


class _ReplayTransport(httpx.BaseTransport):
    """Serve the page.goto body once so unblock-fetch does not request the origin again."""

    def __init__(self, status: int, body: str) -> None:
        self._status, self._body, self._replayed = status, body, False
        self._real = httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if not self._replayed:
            self._replayed = True
            return httpx.Response(self._status, text=self._body)
        return self._real.handle_request(request)


def _resolve(
    response: Any, body: str, api_key: Optional[str], base_url: Optional[str]
) -> FallbackResult:
    status, url = response.status, response.url
    if not is_blocked(status, body):
        return FallbackResult("browser", status, body, url, response)
    client = httpx.Client(transport=_ReplayTransport(status, body))
    try:
        result: UnblockResponse = fetch_with_fallback(
            url, api_key=api_key, base_url=base_url, client=client
        )
    finally:
        client.close()
    if result.via != "alterlab":
        return FallbackResult("browser", status, body, url, response)
    return FallbackResult("alterlab", result.status_code, result.text, url, response)


def with_fallback(
    response: Any, *, api_key: Optional[str] = None, base_url: Optional[str] = None
) -> FallbackResult:
    """``with_fallback(page.goto(url))`` for Playwright's sync API."""
    if response is None:
        return FallbackResult("browser", 0, "", "")
    return _resolve(response, response.text(), api_key, base_url)


async def async_with_fallback(
    response: Awaitable[Any],
    *,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None
) -> FallbackResult:
    """``await async_with_fallback(page.goto(url))`` for Playwright's async API."""
    resolved = await response
    if resolved is None:
        return FallbackResult("browser", 0, "", "")
    body = await resolved.text()
    # The blocking HTTP client must not run on the event loop.
    import asyncio

    return await asyncio.to_thread(_resolve, resolved, body, api_key, base_url)


__all__ = ["with_fallback", "async_with_fallback", "FallbackResult", "__version__"]
