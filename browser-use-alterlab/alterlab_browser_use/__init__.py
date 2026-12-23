"""browser-use action: read a URL directly, fall back to AlterLab only when it is blocked."""

from typing import Any, Callable, Optional

import httpx
from unblock_fetch import get as fetch_with_fallback

__version__ = "0.1.0"

ACTION_DESCRIPTION = (
    "Read a web page without the browser. Use it when navigating to a URL shows a CAPTCHA, a "
    "Cloudflare or other anti-bot challenge, or a block page. It fetches directly and uses "
    "AlterLab only if the page is blocked."
)


def _tag_request(request: httpx.Request) -> None:
    """Name this adapter on AlterLab calls made by unblock-fetch.

    The keyless-trial mint keeps unblock-fetch's own name: the API applies its trial caps by it.
    """
    if "X-AlterLab-Source" in request.headers and not request.url.path.endswith(
        "/agent/trial"
    ):
        request.headers["X-AlterLab-Source"] = f"browser-use/{__version__}"


def _fetch_tagged(url: str, **kwargs: Any) -> Any:
    with httpx.Client(
        follow_redirects=True, event_hooks={"request": [_tag_request]}
    ) as client:
        return fetch_with_fallback(url, client=client, **kwargs)


def fetch_blocked_page(
    url: str,
    *,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    max_chars: int = 20000,
    fetch: Callable[..., Any] = _fetch_tagged,
) -> str:
    """Return the page text (truncated to ``max_chars``) prefixed with how it was fetched."""
    result = fetch(url, api_key=api_key, base_url=base_url)
    text = result.text[:max_chars]
    return f"[{result.via} status={result.status_code}] {url}\n{text}"


def register_alterlab_actions(
    controller: Any, *, api_key: Optional[str] = None, base_url: Optional[str] = None
) -> Callable[[str], str]:
    """Register ``fetch_blocked_page`` on a browser-use ``Controller``."""

    def fetch_blocked_page_action(url: str) -> str:
        return fetch_blocked_page(url, api_key=api_key, base_url=base_url)

    controller.registry.action(ACTION_DESCRIPTION)(fetch_blocked_page_action)
    return fetch_blocked_page_action


__all__ = [
    "fetch_blocked_page",
    "register_alterlab_actions",
    "ACTION_DESCRIPTION",
    "__version__",
]
