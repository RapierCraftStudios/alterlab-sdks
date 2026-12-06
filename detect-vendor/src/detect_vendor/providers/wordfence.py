"""Wordfence/WordPress WAF detection provider.

Wordfence is the most widely deployed WordPress security plugin. Its block
pages have stable, vendor-specific JS variable markers that are never
present in legitimate WordPress content.

Detection strategy:
1. Check for Wordfence-injected JS variables (wfErrorServicesData) — definitive
2. Check for block-page-specific asset URLs (wordfence.com domain only)
3. Check for Wordfence CSS class markers on 403 responses
4. Check for Wordfence WAF HTTP headers (some configurations)

Pattern safety rules:
- NEVER match generic Wordfence plugin assets (/wp-content/plugins/wordfence/)
  because Wordfence loads these on EVERY WordPress page it protects, not only
  block pages. Matching them would flag all successful WordPress scrapes.
- ONLY match patterns that are exclusively present on block pages:
  wfErrorServicesData, wf_waf_error (JS error state variables),
  wordfence.com external domain links (only in block page body).
"""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider


class WordfenceProvider(BaseProvider):
    """Detects Wordfence/WordPress WAF block pages.

    Wordfence block pages fall into two categories:
    1. Full-page block (403): Wordfence intercepts at PHP level, serves its
       own block page. Contains wfErrorServicesData JS variable.
    2. Theme-wrapped block (200/403): Block page served within WordPress theme
       wrapper. Contains Wordfence CSS classes and JS error variables alongside
       theme scaffolding that confuses generic semantic detectors.

    IMPORTANT: Do NOT add /wp-content/plugins/wordfence/ as a detection pattern.
    Wordfence loads plugin assets (JS/CSS) via wp_head() on every WordPress page
    it protects, so that path appears in successful scrapes too.
    """

    # Definitive Wordfence JS error variables — only present on block pages.
    # wfErrorServicesData: populated when Wordfence blocks a request.
    # wf_waf_error: set when the Wordfence WAF intercepts and blocks.
    # NOT included: wordfence_lpc (login page cache token — appears on
    # all WordPress pages with the Wordfence login security feature enabled).
    DEFINITIVE_PATTERNS: List[re.Pattern] = [
        re.compile(r"wfErrorServicesData", re.IGNORECASE),
        re.compile(r"wf_waf_error", re.IGNORECASE),
    ]

    # Block-page-specific external URLs — only present in Wordfence block page HTML.
    # These link to wordfence.com and are injected into the block page body.
    # They do NOT appear in Wordfence's wp_head() output on normal pages.
    BLOCK_URL_PATTERNS: List[re.Pattern] = [
        re.compile(r"wordfence\.com/wf-failed-logins", re.IGNORECASE),
        re.compile(r"wordfence\.com/learn-more", re.IGNORECASE),
        re.compile(r"wordfence\.com/wp-sitemap", re.IGNORECASE),
    ]

    # Wordfence CSS class markers on the block container.
    # Combined with 401/403 status they are high-confidence Wordfence blocks.
    # CSS classes like wf-block and wfCaptcha are only added by Wordfence
    # to its own block/captcha pages, not to regular page output.
    CSS_CLASS_PATTERNS: List[re.Pattern] = [
        re.compile(r'class=["\'][^"\']*wf-?block', re.IGNORECASE),
        re.compile(r'id=["\']wf-?block', re.IGNORECASE),
        re.compile(r"wfCaptcha", re.IGNORECASE),
        re.compile(r"wf-block-page", re.IGNORECASE),
    ]

    # Wordfence WAF HTTP headers (present in some enterprise configurations).
    WAF_HEADER_PREFIXES: List[str] = [
        "x-wf-",
        "x-wordfence-",
    ]

    def __init__(self):
        # Priority 25: higher than GenericBlockProvider (10) but lower than
        # major enterprise WAFs (85-100). Wordfence is a plugin-level WAF,
        # not a CDN/network-level system.
        super().__init__(name="wordfence", priority=25)

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect Wordfence block pages."""
        # Check for definitive Wordfence JS error variables — fire immediately,
        # regardless of status code. These only appear on block pages.
        pattern = self._check_patterns(html, self.DEFINITIVE_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.WORDFENCE,
                confidence=0.95,
                pattern=pattern,
                solvable=False,
                block_type="wordfence_js_variable",
            )

        # Check for block-page-specific Wordfence URLs.
        # These external links only appear in the Wordfence-generated block page body.
        pattern = self._check_patterns(html, self.BLOCK_URL_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.WORDFENCE,
                confidence=0.9,
                pattern=pattern,
                solvable=False,
                block_type="wordfence_block_url",
            )

        # Check for Wordfence CSS classes. These are less definitive alone but
        # combined with a 403 status they are high-confidence Wordfence blocks.
        pattern = self._check_patterns(html, self.CSS_CLASS_PATTERNS)
        if pattern and status_code in (401, 403):
            return self._make_result(
                ChallengeType.WORDFENCE,
                confidence=0.85,
                pattern=pattern,
                solvable=False,
                block_type="wordfence_css_class",
                status=str(status_code),
            )

        # Check for Wordfence WAF headers (enterprise/custom configurations).
        waf_headers = self._check_headers(headers, self.WAF_HEADER_PREFIXES)
        if waf_headers and status_code in (401, 403):
            return self._make_result(
                ChallengeType.WORDFENCE,
                confidence=0.85,
                solvable=False,
                block_type="wordfence_header",
                headers=",".join(waf_headers),
                status=str(status_code),
            )

        return no_challenge()
