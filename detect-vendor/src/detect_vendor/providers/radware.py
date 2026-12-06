"""Radware Bot Manager / ShieldSquare challenge detection provider.

Radware Bot Manager (formerly ShieldSquare) is frequently layered behind
another CDN/WAF front door: the WAF passes suspicious traffic through a
cross-domain redirect to validate.perfdrive.com (or captcha.perfdrive.com /
cdn.perfdrive.com) for a device-fingerprint / cookie-based bot check. The
challenge page template is consistent across customers -- title "ShieldSquare
Captcha" or "Radware Error Page", a stylesheet from captcha.perfdrive.com, the
aperture.js device-fingerprint loader, and __uzma/__uzmb/__uzmc/__uzmd
tracking cookies.

Structurally this is an IP-reputation / device-fingerprint gate reached via
redirect, rather than a heavyweight browser-sensor challenge.

Detection is body-marker-first (not header-based): by the time a
redirect-following HTTP client reaches this page, any CDN-layer headers and
cookies from the initial redirecting hop are no longer visible in the final
response -- those belong to the WAF/CDN layer sitting in front of Radware,
not to the Radware challenge page itself. As a result this challenge can go
undetected by vendor-specific providers further up the chain and fall
through to (at best) a generic soft-block heuristic, or be missed entirely.
"""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider


class RadwareProvider(BaseProvider):
    """Detects Radware Bot Manager / ShieldSquare challenge pages.

    Radware Bot Manager is commonly reached via a cross-domain redirect to
    validate.perfdrive.com. The challenge page template is consistent enough
    across customers to detect reliably from body content alone, without
    depending on headers or the original request URL being forwarded to the
    detector (some call sites omit both).
    """

    # Body markers unique to the Radware/ShieldSquare challenge page template.
    # `html` is already lowercased by the orchestrator before it reaches
    # providers; IGNORECASE is kept for defensive parity with other providers
    # in this package and for direct/unit test callers that pass mixed-case
    # input.
    BODY_PATTERNS: List[re.Pattern] = [
        re.compile(r"shieldsquare", re.IGNORECASE),
        re.compile(r"perfdrive\.com", re.IGNORECASE),
        re.compile(r"radware\s+error\s+page", re.IGNORECASE),
    ]

    # ShieldSquare/Radware's own tracking-cookie family (__uzma..__uzmd).
    # Distinctive enough to use as a corroborating confidence signal when the
    # Set-Cookie header is available -- never required, since headers are not
    # always forwarded to the detector.
    COOKIE_PATTERN = re.compile(r"__uzm[a-d]=", re.IGNORECASE)

    def __init__(self):
        super().__init__(name="radware", priority=84)

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect Radware Bot Manager / ShieldSquare challenge pages."""
        body_pattern = self._check_patterns(html, self.BODY_PATTERNS)
        if not body_pattern:
            return no_challenge()

        set_cookie = headers.get("set-cookie", "") if headers else ""
        has_uzm_cookie = bool(self.COOKIE_PATTERN.search(set_cookie))

        # Structurally an IP-reputation / device-fingerprint gate reached via
        # redirect.
        return self._make_result(
            ChallengeType.RADWARE,
            confidence=0.9 if has_uzm_cookie else 0.8,
            pattern=body_pattern,
            type="ip_reputation",
            can_retry_http=True,
        )
