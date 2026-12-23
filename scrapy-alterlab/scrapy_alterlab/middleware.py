"""Downloader middleware: a response classified as a challenge or block is re-fetched via AlterLab.

Classification is the signal-based ``unblock_fetch.is_blocked`` (status plus generic challenge
markers and empty JavaScript shells). There is no host or domain list. The AlterLab request
carries no tier, so the API starts at its lowest one.
"""

from typing import Any, Optional

import httpx
from scrapy.exceptions import NotConfigured
from scrapy.http import HtmlResponse, Response, TextResponse
from twisted.internet.threads import deferToThread
from unblock_fetch import get as fetch_with_fallback
from unblock_fetch import is_blocked

from scrapy_alterlab import __version__

META_SKIP = "dont_alterlab"
META_VIA = "alterlab_via"


def _tag_request(request: httpx.Request) -> None:
    """Name this adapter on AlterLab calls made by unblock-fetch.

    The keyless-trial mint keeps unblock-fetch's own name: the API applies its trial caps by it.
    """
    if "X-AlterLab-Source" in request.headers and not request.url.path.endswith(
        "/agent/trial"
    ):
        request.headers["X-AlterLab-Source"] = f"scrapy/{__version__}"


class _ReplayTransport(httpx.BaseTransport):
    """Serve the already-downloaded response once, so unblock-fetch does not re-request the origin."""

    def __init__(self, status: int, body: bytes) -> None:
        self._status, self._body, self._replayed = status, body, False
        self._real = httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if not self._replayed:
            self._replayed = True
            return httpx.Response(self._status, content=self._body)
        return self._real.handle_request(request)


def _body_text(response: Response) -> str:
    if isinstance(response, TextResponse):
        return response.text
    return response.body.decode("utf-8", errors="replace")


class AlterLabFallbackMiddleware:
    """Enable with ``DOWNLOADER_MIDDLEWARES = {"scrapy_alterlab.middleware.AlterLabFallbackMiddleware": 950}``.

    Settings: ``ALTERLAB_API_KEY`` (optional, a free trial key is requested without one),
    ``ALTERLAB_BASE_URL``, ``ALTERLAB_FALLBACK_ENABLED`` (default True). Set
    ``request.meta["dont_alterlab"] = True`` to opt a request out.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 20.0,
    ) -> None:
        self.api_key, self.base_url, self.timeout = api_key, base_url, timeout

    @classmethod
    def from_crawler(cls, crawler: Any) -> "AlterLabFallbackMiddleware":
        settings = crawler.settings
        if not settings.getbool("ALTERLAB_FALLBACK_ENABLED", True):
            raise NotConfigured
        return cls(
            api_key=settings.get("ALTERLAB_API_KEY"),
            base_url=settings.get("ALTERLAB_BASE_URL"),
            timeout=settings.getfloat("DOWNLOAD_TIMEOUT", 20.0),
        )

    def process_response(
        self, request: Any, response: Response, spider: Any = None
    ) -> Any:
        if request.meta.get(META_SKIP) or not is_blocked(
            response.status, _body_text(response)
        ):
            return response
        return deferToThread(self._fallback, request, response)

    def _fallback(self, request: Any, response: Response) -> Response:
        client = httpx.Client(
            transport=_ReplayTransport(response.status, response.body),
            event_hooks={"request": [_tag_request]},
        )
        try:
            result = fetch_with_fallback(
                response.url,
                timeout=self.timeout,
                api_key=self.api_key,
                base_url=self.base_url,
                client=client,
            )
        except Exception:
            return response
        finally:
            client.close()
        if result.via != "alterlab":
            return response
        request.meta[META_VIA] = "alterlab"
        return HtmlResponse(
            url=response.url,
            status=result.status_code,
            body=result.text.encode("utf-8"),
            encoding="utf-8",
            request=request,
        )
