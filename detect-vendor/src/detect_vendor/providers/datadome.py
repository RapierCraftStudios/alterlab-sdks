"""DataDome challenge detection provider."""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider


class DataDomeProvider(BaseProvider):
    """Detects DataDome challenges.

    DataDome serves challenges via captcha-delivery.com, datadome.co, and
    device-verify.datadome.co (Device Check) domains.
    Typically returns 403 with challenge page or redirects to CAPTCHA.
    """

    # DataDome detection patterns.
    # All patterns are CDN domain references or DataDome-specific JS identifiers.
    # The bare r"datadome" pattern is intentionally excluded: it matches any page
    # that mentions the company name in body text (blog posts, WAF comparison
    # articles, security vendor listings). The CDN-specific patterns below
    # uniquely identify active DataDome challenge delivery and are sufficient.
    PATTERNS: List[re.Pattern] = [
        re.compile(r"api-js\.datadome\.co", re.IGNORECASE),
        re.compile(r"dd_popup", re.IGNORECASE),
        re.compile(r"dd_captcha", re.IGNORECASE),
        re.compile(r"captcha-delivery\.com", re.IGNORECASE),
        re.compile(r"geo\.captcha-delivery", re.IGNORECASE),
        re.compile(r"ct\.captcha-delivery", re.IGNORECASE),
        re.compile(r"js\.datadome\.co", re.IGNORECASE),
        re.compile(r"datadome\.co/captcha", re.IGNORECASE),
        re.compile(r"device-verify\.datadome\.co", re.IGNORECASE),
    ]

    # DataDome headers
    HEADERS: List[str] = [
        "x-datadome-cid",
        "x-datadome",
        "x-dd-b",
    ]

    def __init__(self):
        super().__init__(name="datadome", priority=95)

    def _classify_subtype(self, html: str, url: Optional[str] = None) -> str:
        """Classify the DataDome challenge sub-type from HTML content and URL.

        DataDome has three distinct challenge delivery mechanisms:

        - sensor: Inline JS sensor (i.js / initialCid)
        - captcha: Interactive slider/puzzle CAPTCHA (c.js / captchaUrl /
          iframe)
        - device_check: Device fingerprint challenge via
          device-verify.datadome.co

        Args:
            html: Response HTML content
            url: Optional response URL for device-check detection

        Returns:
            Sub-type string: "sensor", "captcha", "device_check", or "unknown"
        """
        # Device check — check URL first (most specific signal)
        if url and "device-verify.datadome.co" in url.lower():
            return "device_check"

        # Device check — check HTML content
        if re.search(r"device-verify\.datadome\.co", html, re.IGNORECASE):
            return "device_check"

        # Sensor (i.js) — invisible JS challenge
        if "/i.js" in html or "initialCid" in html:
            return "sensor"

        # Also detect api-js.datadome.co as sensor (it serves the sensor script)
        if re.search(r"api-js\.datadome\.co", html, re.IGNORECASE):
            return "sensor"

        # CAPTCHA delivery — interactive challenge
        has_captcha_domain = bool(
            re.search(r"captcha-delivery\.com", html, re.IGNORECASE)
        )
        has_captcha_script = "/c.js" in html or "captchaUrl" in html

        if has_captcha_domain and has_captcha_script:
            return "captcha"

        # CAPTCHA iframe detection (fallback for embedded CAPTCHAs)
        html_lower = html.lower()
        if "iframe" in html_lower and "captcha" in html_lower:
            return "captcha"

        # If we matched a captcha-delivery pattern but no specific script,
        # still classify as captcha (it's the delivery domain)
        if has_captcha_domain:
            return "captcha"

        # Unknown — header-only detection or ambiguous patterns
        return "unknown"

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect DataDome challenges."""
        # Check headers
        has_dd_header = any(h in headers for h in self.HEADERS)

        # Check content patterns
        pattern = self._check_patterns(html, self.PATTERNS)

        if pattern or has_dd_header:
            # Determine confidence based on signals
            confidence = 0.95 if has_dd_header else 0.85

            # Classify sub-type from HTML and URL
            subtype = self._classify_subtype(html, url)

            return self._make_result(
                ChallengeType.DATADOME,
                confidence=confidence,
                pattern=pattern or "header",
                has_header=has_dd_header,
                datadome_subtype=subtype,
            )

        return no_challenge()
