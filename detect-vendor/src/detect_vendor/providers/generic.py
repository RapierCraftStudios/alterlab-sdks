"""Generic block detection provider.

Handles generic blocks, access denied, TLS fingerprint blocks,
and search engine specific challenges.
"""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider


class GenericBlockProvider(BaseProvider):
    """Detects generic blocks and access denied pages.

    This is a fallback provider for blocks that don't match specific
    anti-bot systems. Checked last after all specific providers.
    """

    # Generic block patterns (only checked for 401/403 responses).
    # These must be SPECIFIC anti-bot phrases, not generic error messages.
    # "Forbidden" and "Access Denied" alone are standard HTTP error text that
    # legitimate servers return — matching them flags real 403 permission pages.
    BLOCK_PATTERNS: List[re.Pattern] = [
        re.compile(r"you\s+have\s+been\s+blocked", re.IGNORECASE),
        re.compile(r"your\s+ip\s+has\s+been\s+blocked", re.IGNORECASE),
        re.compile(r"your\s+ip\s+address\s+has\s+been\s+blocked", re.IGNORECASE),
        re.compile(r"bot\s+detected", re.IGNORECASE),
        re.compile(r"automated\s+access\s+detected", re.IGNORECASE),
        re.compile(r"unusual\s+traffic\s+from\s+your", re.IGNORECASE),
        re.compile(
            r"please\s+verify\s+you\s+are\s+(human|not\s+a\s+robot)", re.IGNORECASE
        ),
        re.compile(r"browser\s+check\s+required", re.IGNORECASE),
    ]

    # Generic WAF block patterns — ambiguous phrases that appear on both real
    # 403 permission pages AND WAF block pages. Only matched when the status
    # code is 401/403 AND a lightweight structural heuristic (see
    # _looks_like_block_page below) flags the page as a likely block page
    # (minimal HTML structure, very little visible text).
    #
    # This restores coverage for custom WAF block pages ("Access Denied"),
    # cloud WAF messages ("Suspicious activity detected"), and generic nginx/
    # Apache bot blocks ("403 Forbidden - Access Denied") that have no vendor-
    # specific structural markers and would otherwise be missed entirely.
    GENERIC_WAF_PATTERNS: List[re.Pattern] = [
        re.compile(r"access\s+denied", re.IGNORECASE),
        re.compile(r"forbidden", re.IGNORECASE),
        re.compile(r"request\s+blocked", re.IGNORECASE),
        re.compile(r"suspicious\s+activity", re.IGNORECASE),
        re.compile(r"security\s+check", re.IGNORECASE),
        re.compile(r"browser\s+check", re.IGNORECASE),
    ]

    # TLS/Fingerprint detection patterns — must be specific enough to avoid
    # matching normal content. "ja3" alone is too short (matches "ja3" in any word).
    TLS_FINGERPRINT_PATTERNS: List[re.Pattern] = [
        re.compile(r"ja3\s+fingerprint", re.IGNORECASE),
        re.compile(r"ja4\s+fingerprint", re.IGNORECASE),
        re.compile(r"tls\s+fingerprint\s+(blocked|denied|rejected)", re.IGNORECASE),
        re.compile(
            r"client\s+fingerprint\s+(blocked|denied|rejected|invalid)", re.IGNORECASE
        ),
        re.compile(r"invalid\s+tls\s+client", re.IGNORECASE),
    ]

    # Google-specific patterns
    GOOGLE_JS_PATTERNS: List[re.Pattern] = [
        re.compile(r"google\.com/sorry", re.IGNORECASE),
        re.compile(r"unusual traffic from your computer", re.IGNORECASE),
    ]

    GOOGLE_CONSENT_PATTERNS: List[re.Pattern] = [
        re.compile(r"consent\.google", re.IGNORECASE),
        re.compile(r"consent\.youtube", re.IGNORECASE),
    ]

    # Bing-specific patterns
    BING_CAPTCHA_PATTERNS: List[re.Pattern] = [
        re.compile(r"bing\.com/captcha", re.IGNORECASE),
        re.compile(r"cn\.bing\.com/captcha", re.IGNORECASE),
    ]

    # High-confidence WAF block phrases that are specific enough to never
    # appear in legitimate website content — checked regardless of status code.
    #
    # Rationale: some WAF vendors return HTTP 200 on block/challenge pages to
    # defeat scraper retry logic that only retries 4xx responses. Phrases here
    # must be:
    #   1. Highly specific to WAF-generated block pages
    #   2. Not plausibly present in real article/product/search content
    #   3. Semantically unambiguous about bot detection
    #
    # Confidence is 0.65 (vs 0.8 for confirmed 4xx) to reflect that a 200
    # status code carries inherent uncertainty — the page might be a legitimate
    # policy or compliance page in rare edge cases.
    HTTP_200_BLOCK_PATTERNS: List[re.Pattern] = [
        re.compile(
            r"unusual\s+(activity|traffic)\s+from\s+(the\s+)?ip\s+address",
            re.IGNORECASE,
        ),
        re.compile(
            r"your\s+access\s+to\s+this\s+(site|page)\s+has\s+been\s+blocked",
            re.IGNORECASE,
        ),
        re.compile(r"automated\s+access\s+to\s+this\s+(site|page)", re.IGNORECASE),
        # Network-security WAF block page — matches only "blocked by network
        # security" (not the leading "you have"/"you've") so it fires
        # independent of contraction — the existing BLOCK_PATTERNS entry
        # `you\s+have\s+been\s+blocked` requires the literal word "have" and
        # misses "You've been blocked" entirely.
        re.compile(r"blocked\s+by\s+network\s+security", re.IGNORECASE),
    ]

    # Robot Check style CAPTCHA patterns (used by some large e-commerce sites).
    #
    # This detection returns HTTP 200 for its Robot Check CAPTCHA page with no
    # external CAPTCHA vendor scripts. All three markers are exclusive to this
    # interstitial and never appear in real product/search pages:
    #   1. /errors/validateCaptcha — the URL path hardcoded in the CAPTCHA form
    #      action and page links. Never present in product page HTML.
    #   2. "Type the characters you see in this image" — the CAPTCHA instruction
    #      text rendered on the form. Unambiguous image CAPTCHA prompt.
    #   3. <title>Robot Check</title> — the exact page title for this
    #      interstitial. Real product pages never have this title.
    #
    # Any single match is sufficient for detection (OR logic via _check_patterns).
    # Confidence 0.85: higher than generic HTTP_200_BLOCK_PATTERNS (0.65) because
    # these phrases are specific and virtually zero false-positive risk.
    ROBOT_CHECK_PATTERNS: List[re.Pattern] = [
        re.compile(r"/errors/validatecaptcha", re.IGNORECASE),
        re.compile(
            r"type\s+the\s+characters\s+you\s+see\s+in\s+this\s+image",
            re.IGNORECASE,
        ),
        re.compile(r"<title>\s*robot\s+check\s*</title>", re.IGNORECASE),
    ]

    def __init__(self):
        # Low priority - checked after all specific providers
        super().__init__(name="generic", priority=10)

    def _looks_like_block_page(self, html: str) -> bool:
        """Lightweight structural heuristic for whether a page looks like a
        bare-bones WAF interstitial rather than real site content.

        Real permission/error pages typically retain site chrome — nav,
        header/footer, multiple paragraphs of text. WAF block pages are
        usually a minimal HTML shell with a single short message. This is a
        simple size/structure heuristic, not a full content classifier.
        """
        if len(html) > 3000:
            return False
        # Very few structural tags (no nav/header/footer/article) is
        # consistent with a bare interstitial.
        structural_tags = ("<nav", "<header", "<footer", "<article", "<main")
        if any(tag in html for tag in structural_tags):
            return False
        return True

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect generic blocks."""
        # Check TLS fingerprint blocks first
        pattern = self._check_patterns(html, self.TLS_FINGERPRINT_PATTERNS)
        if pattern and status_code in (403, 401):
            return self._make_result(
                ChallengeType.TLS_FINGERPRINT,
                confidence=0.75,
                pattern=pattern,
                recommendation="use_curl_cffi",
            )

        # Check Google-specific
        pattern = self._check_patterns(html, self.GOOGLE_JS_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.GOOGLE_JS,
                confidence=0.9,
                pattern=pattern,
            )

        pattern = self._check_patterns(html, self.GOOGLE_CONSENT_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.GOOGLE_CONSENT,
                confidence=0.85,
                pattern=pattern,
            )

        # Check Bing-specific
        pattern = self._check_patterns(html, self.BING_CAPTCHA_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.BING_CAPTCHA,
                confidence=0.9,
                pattern=pattern,
            )

        # Check Robot Check style CAPTCHA — HTTP 200 with a small interstitial
        # not caught by CaptchaProvider or vendor-specific checks.
        pattern = self._check_patterns(html, self.ROBOT_CHECK_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.CAPTCHA_GENERIC,
                confidence=0.85,
                pattern=pattern,
                captcha_type="robot_check",
                solvable=False,
            )

        # High-confidence WAF block patterns — checked on ALL status codes.
        # These phrases are specific enough that false positives on legitimate
        # 200 pages are negligible. Confidence is penalised vs 4xx detections
        # (0.65 vs 0.8) to reflect the inherent uncertainty of a 200 response.
        pattern = self._check_patterns(html, self.HTTP_200_BLOCK_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.ACCESS_DENIED,
                confidence=0.65,
                pattern=pattern,
                solvable=False,
                waf_detection="http_200_block_pattern",
            )

        # Generic block patterns (only for 401/403)
        if status_code in (401, 403):
            pattern = self._check_patterns(html, self.BLOCK_PATTERNS)
            if pattern:
                return self._make_result(
                    ChallengeType.ACCESS_DENIED,
                    confidence=0.8,
                    pattern=pattern,
                    solvable=False,
                )

            # Ambiguous WAF patterns — require structural evidence that this is
            # a block page, not a legitimate 403 permission/error page.
            # Real permission pages have semantic HTML structure (nav, articles,
            # footers); WAF block pages are typically bare-bones interstitials.
            pattern = self._check_patterns(html, self.GENERIC_WAF_PATTERNS)
            if pattern and self._looks_like_block_page(html):
                return self._make_result(
                    ChallengeType.ACCESS_DENIED,
                    confidence=0.7,
                    pattern=pattern,
                    solvable=False,
                    waf_detection="generic_structure_confirmed",
                )

        return no_challenge()
