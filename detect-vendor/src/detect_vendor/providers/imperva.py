"""Imperva/Incapsula challenge detection provider.

Differentiates between:
1. JS-required challenges (reese84, ___utmvc, JS shell) -> IMPERVA_JS_REQUIRED
2. Soft blocks (TLS fingerprint, IP reputation) -> IMPERVA_SOFT_BLOCK
3. Unknown Imperva -> IMPERVA (assume browser needed)
"""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider


class ImpervaProvider(BaseProvider):
    """Detects Imperva/Incapsula challenges with type differentiation.

    This distinction allows callers to retry soft blocks with a lighter-weight
    HTTP client instead of always escalating to a full browser.
    """

    # JS challenge indicators (require browser)
    JS_CHALLENGE_KEYWORDS: List[str] = [
        "reese84",  # Imperva's advanced JS fingerprinting
        "___utmvc",  # Another Imperva JS challenge cookie
        "utmvc",
    ]

    # JS shell pattern (obfuscated script paths).
    #
    # Imperva JS shell paths are opaque hashes with no file extension, e.g.:
    #   /abc-def-ghi-jkl-mno
    # Webpack/Next.js chunk names share the same hyphenated-word structure but
    # always end with a file extension (.js, .css, .ts, etc.).  The negative
    # lookahead (?![^"]*\.[a-z]{2,5}") excludes any src value that contains a
    # dot-extension before the closing quote, eliminating the false-positive class.
    # A co-occurrence guard in detect() provides a second layer of protection.
    JS_SHELL_PATTERN: re.Pattern = re.compile(
        r'<script[^>]+src="\/[a-z]+-[a-z]+-[a-z]+-[a-z]+-(?![^"]*\.[a-z]{2,5}")[^"]*"[^>]*>',
        re.IGNORECASE,
    )

    # Interactive block patterns
    INTERACTIVE_PATTERNS: List[re.Pattern] = [
        re.compile(r"pardon\s+our\s+interruption", re.IGNORECASE),
        re.compile(r"made\s+us\s+think\s+you\s+were\s+a\s+bot", re.IGNORECASE),
    ]

    # Soft block indicators (cookies/headers without JS requirement)
    SOFT_BLOCK_PATTERNS: List[re.Pattern] = [
        re.compile(r"incapsula", re.IGNORECASE),
        re.compile(r"_incap_", re.IGNORECASE),
        re.compile(r"visid_incap", re.IGNORECASE),
        re.compile(r"nlbi_", re.IGNORECASE),
    ]

    # General Imperva patterns.
    #
    # The bare r"imperva" pattern is intentionally excluded: it matches any page
    # that mentions Imperva in body text, including security vendor comparisons,
    # WAF listing articles, and blog posts. Vendor-exclusive markers (incapsula,
    # _incap_*, visid_incap_*, nlbi_*, reese84, ___?utmvc) cover all real
    # Imperva challenge pages without producing content-page false positives.
    GENERAL_PATTERNS: List[re.Pattern] = [
        re.compile(r"incapsula", re.IGNORECASE),
        re.compile(r"_incap_", re.IGNORECASE),
        re.compile(r"visid_incap", re.IGNORECASE),
        re.compile(r"nlbi_", re.IGNORECASE),
        re.compile(r"reese84", re.IGNORECASE),
        re.compile(r"___?utmvc", re.IGNORECASE),
        re.compile(r"pardon\s+our\s+interruption", re.IGNORECASE),
        re.compile(r"docs\.imperva\.com", re.IGNORECASE),
    ]

    def __init__(self):
        super().__init__(name="imperva", priority=85)

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect Imperva challenges with type differentiation."""
        # Check for Imperva headers
        incap_header = any(
            h.startswith("x-cdn") or "incap" in h for h in headers.keys()
        )

        # Check for JS-requiring challenges first (most specific)
        for keyword in self.JS_CHALLENGE_KEYWORDS:
            if keyword in html:
                return self._make_result(
                    ChallengeType.IMPERVA_JS_REQUIRED,
                    confidence=0.95,
                    pattern=keyword,
                    type="js_challenge",
                    requires_browser=True,
                )

        # Compute soft_pattern once — used both for the co-occurrence guard below
        # and for result details in the soft-block detection path.
        soft_pattern = self._check_patterns(html, self.SOFT_BLOCK_PATTERNS)

        # Check for JS shell (obfuscated script path).
        #
        # Co-occurrence guard: only fire when at least one other Imperva signal
        # is present (CDN header or a known Incapsula body indicator).  Without
        # this guard the regex can fire on extension-less SPA routes that survive
        # the file-extension negative lookahead in JS_SHELL_PATTERN.
        has_imperva_signal = incap_header or bool(soft_pattern)
        if has_imperva_signal and self.JS_SHELL_PATTERN.search(html):
            return self._make_result(
                ChallengeType.IMPERVA_JS_REQUIRED,
                confidence=0.85,
                pattern="js_shell_obfuscated_script",
                type="js_shell",
                requires_browser=True,
            )

        # Check for interactive block patterns
        pattern = self._check_patterns(html, self.INTERACTIVE_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.IMPERVA_JS_REQUIRED,
                confidence=0.9,
                pattern=pattern,
                type="interactive_block",
                requires_browser=True,
            )

        # HTTP 403/401/406 with Incapsula indicators but no JS challenge = soft block
        if (soft_pattern or incap_header) and status_code in (403, 401, 406):
            return self._make_result(
                ChallengeType.IMPERVA_SOFT_BLOCK,
                confidence=0.85,
                pattern=soft_pattern or "header",
                type="soft_block",
                status_code=str(status_code),
                can_retry_http=True,
            )

        # Generic Imperva detection (fallback)
        general_pattern = self._check_patterns(html, self.GENERAL_PATTERNS)
        if general_pattern or incap_header:
            # If HTTP 200 with soft indicators, treat as soft block
            if status_code == 200 and (soft_pattern or incap_header):
                return self._make_result(
                    ChallengeType.IMPERVA_SOFT_BLOCK,
                    confidence=0.7,
                    pattern=general_pattern or "header",
                    type="unknown_soft",
                    can_retry_http=True,
                )
            # Otherwise assume browser needed
            return self._make_result(
                ChallengeType.IMPERVA,
                confidence=0.8 if general_pattern else 0.7,
                pattern=general_pattern or "header",
            )

        return no_challenge()
