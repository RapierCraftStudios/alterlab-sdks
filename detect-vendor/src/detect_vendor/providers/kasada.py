"""Kasada challenge detection provider."""

import json
import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider


class KasadaProvider(BaseProvider):
    """Detects Kasada challenges.

    Kasada uses advanced obfuscation and x-kpsdk headers.
    """

    # Kasada detection patterns.
    # All patterns are Kasada-proprietary identifiers: CDN domain, SDK header name,
    # and JS bundle identifiers. The bare r"kasada" pattern is intentionally excluded:
    # it matches any page that mentions the company name in body text (WAF comparison
    # articles, security vendor listings, blog posts). The CDN domain and SDK
    # identifier patterns below uniquely identify active Kasada challenge delivery
    # and are sufficient without the bare company name.
    PATTERNS: List[re.Pattern] = [
        re.compile(r"cd\.kasada\.io", re.IGNORECASE),
        re.compile(r"x-kpsdk", re.IGNORECASE),
        re.compile(r"kp-cjs", re.IGNORECASE),
        re.compile(r"kpsdk", re.IGNORECASE),
    ]

    # Kasada header prefix
    HEADER_PREFIX: str = "x-kp"

    # Markers that only appear on an active Kasada interstitial (the ips.js
    # challenge runner / bootstrap call). These stay unconditional: they are
    # never present on a passive SDK-carrying page.
    ACTIVE_MARKERS: tuple = ("kpsdk.scriptstart", "/ips.js", "ips.js?")

    def __init__(self):
        super().__init__(name="kasada", priority=75)

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect Kasada challenges."""
        # Check headers
        kp_headers = [h for h in headers if h.startswith(self.HEADER_PREFIX)]
        has_kp_header = len(kp_headers) > 0

        # Check content patterns
        pattern = self._check_patterns(html, self.PATTERNS)

        if pattern or has_kp_header:
            # SDK/header presence alone is passive telemetry on protected
            # pages. Without corroboration (non-2xx status, no real page
            # content, or an active interstitial marker) it is not a challenge.
            if self._is_passive_sdk_page(html, status_code):
                return no_challenge()
            return self._make_result(
                ChallengeType.KASADA,
                confidence=0.95 if pattern else 0.85,
                pattern=pattern or "header",
                has_header=has_kp_header,
            )

        return no_challenge()

    def _is_passive_sdk_page(self, html: str, status_code: Optional[int]) -> bool:
        """True for a served 2xx/404/410 page with real content and no active marker.

        A content-rich origin 404/410 is the origin's own page, not a gate (#41456).
        """
        if status_code is None or not (
            200 <= status_code < 300 or status_code in (400, 404, 410, 412)
        ):
            return False
        html_lower = html.lower()
        if any(m in html_lower for m in self.ACTIVE_MARKERS):
            return False
        return _has_real_page_content(html, html_lower)


def _has_real_page_content(html: str, html_lower: Optional[str] = None) -> bool:
    """Bounded structural check; exact mirror of shared.detection.real_content.

    KEEP IN SYNC with shared/detection/real_content.py (parity test:
    shared/detection/tests/test_vendor_sdk_passive.py).

    Semantic body content (paragraphs or link density) is required before
    structural chrome counts, so a challenge in a copied shell is not rescued.
    """
    if not html:
        return False

    html_lower = html_lower if html_lower is not None else html.lower()

    # Valid JSON API responses are usable content even without HTML structure.
    stripped = html.strip()
    if stripped and stripped[0] in ("{", "["):
        try:
            json.loads(stripped)
        except (json.JSONDecodeError, RecursionError):
            pass
        else:
            return True

    score = 0
    title = _extract_title(html_lower)
    if title is not None:
        if any(ct in title for ct in _challenge_titles()):
            return False
        if len(title) > 5:
            score += 2

    p_count = html_lower.count("</p>")
    a_count = html_lower.count("</a>")
    has_semantic_content = p_count > 0 or a_count > 5

    if has_semantic_content:
        if "<footer" in html_lower:
            score += 1
        if "<nav" in html_lower:
            score += 1
        if "<article" in html_lower:
            score += 1
        if "<main" in html_lower:
            score += 1
        if "<header" in html_lower and "<nav" in html_lower:
            score += 1

    if p_count > 3:
        score += 1
    if p_count > 10:
        score += 1
    if html_lower.count("</div>") > 20:
        score += 1
    if a_count > 10:
        score += 1

    if has_semantic_content:
        if "og:title" in html_lower:
            score += 1
        if "og:description" in html_lower:
            score += 1
        if "application/ld+json" in html_lower:
            score += 1
        if '"description"' in html_lower or 'name="description"' in html_lower:
            score += 1
        if '"canonical"' in html_lower or 'rel="canonical"' in html_lower:
            score += 1

    if len(html) > 80_000 and score >= 3:
        score += 3

    return score >= 4


_MAX_TITLE_CHARS = 1_000


def _extract_title(html_lower: str) -> Optional[str]:
    """Linear-time, length-capped <title> extraction (no regex backtracking).

    KEEP IN SYNC with shared/detection/real_content.py
    """
    start = html_lower.find("<title")
    if start == -1:
        return None
    tag_end = html_lower.find(">", start)
    if tag_end == -1:
        return None
    end = html_lower.find("</title>", tag_end + 1)
    if end == -1:
        return None
    return html_lower[tag_end + 1 : min(end, tag_end + 1 + _MAX_TITLE_CHARS)].strip()


def _challenge_titles() -> tuple:
    """Cloudflare challenge titles plus the generic block title (lazy import)."""
    from detect_vendor.providers.cloudflare import CloudflareProvider

    return tuple(CloudflareProvider.CHALLENGE_TITLES) + ("you have been blocked",)
