"""Vendor detection — identifies which anti-bot system protects a URL."""

from typing import Dict, List, Mapping, Optional, Union

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers import get_default_providers
from detect_vendor.providers.base import ChallengeProvider


class VendorDetector:
    """Identifies anti-bot vendors protecting web resources.

    Orchestrates multiple detection providers. Providers are checked in
    priority order, with short-circuiting on first detection.

    Usage:
        detector = VendorDetector()
        result = detector.detect_from_response(html, status_code, headers)
    """

    def __init__(self, providers: Optional[List[ChallengeProvider]] = None):
        if providers is None:
            providers = get_default_providers()
        self.providers = sorted(providers, key=lambda p: -p.priority)

    def detect_from_response(
        self,
        html: str,
        status_code: int,
        headers: Optional[Dict[str, str]] = None,
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect vendor from an already-fetched HTTP response.

        Works offline. A header-only response (empty body) is still checked, since
        several vendors are identified by headers or cookies alone.
        """
        html = html or ""
        if not html and not headers and status_code != 429:
            return no_challenge()

        html_lower = html.lower()
        headers_lower = {k.lower(): v for k, v in (headers or {}).items()}

        # Rate limit
        if status_code == 429:
            retry_after = headers_lower.get("retry-after", "60")
            return DetectionResult(
                detected=True,
                challenge_type=ChallengeType.RATE_LIMIT,
                confidence=1.0,
                provider="status_code",
                details={"status": 429, "retry_after": retry_after},
            )

        # Check each provider in priority order
        for provider in self.providers:
            try:
                result = provider.detect(html_lower, status_code, headers_lower, url)
                if result.detected:
                    return result
            except Exception:
                continue

        return no_challenge()


def detect(url: str, *, timeout: float = 30.0, follow_redirects: bool = True) -> DetectionResult:
    """Detect which anti-bot vendor protects a URL.

    Fetches the URL and runs all detection providers against the response.

    Args:
        url: URL to check
        timeout: Request timeout in seconds
        follow_redirects: Whether to follow HTTP redirects

    Returns:
        DetectionResult with vendor detection details
    """
    import httpx  # imported lazily: the offline API needs no HTTP client

    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"

    with httpx.Client(
        timeout=timeout,
        follow_redirects=follow_redirects,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    ) as client:
        response = client.get(url)

    detector = VendorDetector()
    headers_dict = dict(response.headers)
    return detector.detect_from_response(
        response.text, response.status_code, headers_dict, str(response.url)
    )


def detect_from_response(
    html: Union[str, int, None] = None,
    status_code: Union[int, Mapping[str, str], None] = 200,
    headers: Union[Mapping[str, str], str, None] = None,
    url: Optional[str] = None,
    *,
    body: Optional[str] = None,
) -> DetectionResult:
    """Detect vendor from an already-fetched HTTP response, without network access.

    Two call forms are accepted:

    * ``detect_from_response(status, headers, body)``: status code first.
    * ``detect_from_response(html, status_code, headers, url)``: the original
      form; ``body=`` may be used instead of ``html``.

    A headers-only response (empty or missing body) is valid.
    """
    if isinstance(html, int) and not isinstance(html, bool):
        # (status, headers, body) form
        status = html
        hdrs = status_code if isinstance(status_code, Mapping) else None
        text = headers if isinstance(headers, str) else body
        return VendorDetector().detect_from_response(text or "", status, hdrs, url)

    text = html if html is not None else body
    status = status_code if isinstance(status_code, int) else 200
    hdrs = headers if isinstance(headers, Mapping) else None
    return VendorDetector().detect_from_response(text or "", status, hdrs, url)
