"""PerimeterX (HUMAN) challenge detection provider."""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider


class PerimeterXProvider(BaseProvider):
    """Detects PerimeterX (HUMAN) challenges.

    Handles:
    - Block pages (_px3, px-captcha)
    - Hold button challenges (Press & Hold)
    - CAPTCHA challenges
    """

    # General PX patterns.
    # All patterns are cookie markers, CDN domain references, or PX-specific JS
    # identifiers. The bare r"perimeterx" pattern is intentionally excluded: it
    # matches any page that mentions the company name in body text (blog posts,
    # WAF comparison articles, security vendor listings). The vendor-exclusive
    # patterns below (_px cookies, CDN domains, challenge identifiers) uniquely
    # identify active PerimeterX challenge delivery and are sufficient.
    PATTERNS: List[re.Pattern] = [
        re.compile(r"_px[\d]+", re.IGNORECASE),
        re.compile(r"_pxhd", re.IGNORECASE),
        re.compile(r"_pxvid", re.IGNORECASE),
        re.compile(r"px-captcha", re.IGNORECASE),
        re.compile(r"px\.human\.com", re.IGNORECASE),
        re.compile(r"/px/client", re.IGNORECASE),
        re.compile(r"human\.com/px", re.IGNORECASE),
        re.compile(r"pxcel\.net", re.IGNORECASE),
        re.compile(r"_pxde", re.IGNORECASE),
        re.compile(r"human-challenge", re.IGNORECASE),
        re.compile(r"client\.perimeterx\.net", re.IGNORECASE),
        # HUMAN Security rebranded CDN domains (post-PerimeterX rebrand)
        re.compile(r"enforcer\.human\.security", re.IGNORECASE),
        re.compile(r"px\.human\.security", re.IGNORECASE),
    ]

    # Hold button markers that only PerimeterX/HUMAN emits.  Safe to classify
    # unconditionally.
    HOLD_BUTTON_EXCLUSIVE_PATTERNS: List[re.Pattern] = [
        re.compile(r"px-hold-button", re.IGNORECASE),
        re.compile(r"pxcaptchahold", re.IGNORECASE),
    ]

    # Generic hold-button copy.  These are ordinary English phrases that appear
    # in articles, game guides and UI copy, so on their own they are not
    # evidence of a PerimeterX challenge.  They classify as a hold-button
    # challenge only with PerimeterX corroboration (see _has_hold_corroboration).
    HOLD_BUTTON_PHRASE_PATTERNS: List[re.Pattern] = [
        re.compile(r"press\s*&\s*hold", re.IGNORECASE),
        re.compile(r"press\s+and\s+hold", re.IGNORECASE),
        re.compile(r"hold\s+the\s+button", re.IGNORECASE),
        re.compile(r"activate\s+and\s+hold", re.IGNORECASE),
    ]

    # Hold button specific patterns (all variants)
    HOLD_BUTTON_PATTERNS: List[re.Pattern] = (
        HOLD_BUTTON_PHRASE_PATTERNS + HOLD_BUTTON_EXCLUSIVE_PATTERNS
    )

    # A served interstitial is a small standalone document.  Mirrors
    # shared.detection.perimeterx_placeholder.INERT_PLACEHOLDER_MIN_PAGE_BYTES.
    HOLD_CHALLENGE_MAX_PAGE_BYTES: int = 30_000

    # CAPTCHA patterns
    CAPTCHA_PATTERNS: List[re.Pattern] = [
        re.compile(r"px-captcha-container", re.IGNORECASE),
        re.compile(r"human\?px-captcha", re.IGNORECASE),
        re.compile(r"captcha\.px-cdn\.net", re.IGNORECASE),
    ]

    # PX header prefixes
    HEADER_PREFIXES: List[str] = ["x-px-", "x-human-"]

    def __init__(self):
        super().__init__(name="perimeterx", priority=90)

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect PerimeterX challenges."""
        # Check headers for PX
        px_headers = self._check_headers(headers, self.HEADER_PREFIXES)
        has_px_header = len(px_headers) > 0

        # Check for hold button challenge first (most specific).  Vendor-exclusive
        # markers are decisive; generic phrases need PerimeterX corroboration.
        pattern = self._check_patterns(html, self.HOLD_BUTTON_EXCLUSIVE_PATTERNS)
        if not pattern:
            phrase = self._check_patterns(html, self.HOLD_BUTTON_PHRASE_PATTERNS)
            if phrase and self._has_hold_corroboration(html, status_code, has_px_header):
                pattern = phrase
        if pattern:
            return self._make_result(
                ChallengeType.PERIMETERX_HOLD_BUTTON,
                confidence=0.95,
                pattern=pattern,
                requires_interaction=True,
            )

        # Check for CAPTCHA challenge
        pattern = self._check_patterns(html, self.CAPTCHA_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.PERIMETERX_CAPTCHA,
                confidence=0.9,
                pattern=pattern,
                requires_interaction=True,
            )

        # Check general PX patterns
        pattern = self._check_patterns(html, self.PATTERNS)
        if pattern or has_px_header:
            return self._make_result(
                ChallengeType.PERIMETERX,
                confidence=0.9 if pattern else 0.8,
                pattern=pattern or "header",
                has_header=has_px_header,
            )

        return no_challenge()

    def _has_hold_corroboration(
        self, html: str, status_code: int, has_px_header: bool
    ) -> bool:
        """True when a generic hold-button phrase is backed by PerimeterX evidence.

        Corroboration is any of: a PX response header, a PX marker in the body,
        or a challenge-shaped response (non-2xx status or a small document).
        """
        if has_px_header:
            return True
        if self._check_patterns(html, self.PATTERNS):
            return True
        if self._check_patterns(html, self.CAPTCHA_PATTERNS):
            return True
        if status_code is not None and status_code >= 400:
            return True
        return len(html) < self.HOLD_CHALLENGE_MAX_PAGE_BYTES
