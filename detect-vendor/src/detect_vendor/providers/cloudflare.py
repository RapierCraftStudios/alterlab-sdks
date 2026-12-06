"""Cloudflare challenge detection provider.

Detection strategy: Strong challenge signals are definitive. Weak signals
(cookie names, script paths) appear on ALL CF-protected sites and must be
corroborated by small page size or challenge-specific page titles before
firing. This prevents false positives on real pages that have CF scripts
loaded as a passive failsafe.
"""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider

# Pre-compiled title extraction regex — used in _has_challenge_title()
_TITLE_RE: re.Pattern = re.compile(
    r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL
)

# Pre-compiled Turnstile widget and attribute regexes — used in _extract_turnstile_variant()
_TURNSTILE_WIDGET_RE: re.Pattern = re.compile(
    r'<(?:div|span)[^>]*(?:class=["\'][^"\']*cf-turnstile[^"\']*["\']'
    r"|data-cf-turnstile)[^>]*>",
    re.IGNORECASE,
)
_TURNSTILE_EXECUTION_RE: re.Pattern = re.compile(
    r'data-execution=["\']([^"\']+)["\']', re.IGNORECASE
)
_TURNSTILE_APPEARANCE_RE: re.Pattern = re.compile(
    r'data-appearance=["\']([^"\']+)["\']', re.IGNORECASE
)


class CloudflareProvider(BaseProvider):
    """Detects Cloudflare challenges.

    Handles:
    - JS challenges (_cf_chl)
    - Managed Challenges (challenge-platform + CF headers)
    - Turnstile CAPTCHA
    - Block pages (403 + cf-ray header)
    - Rate limits (429)
    """

    # Turnstile CAPTCHA patterns (check first - highest priority)
    TURNSTILE_PATTERNS: List[re.Pattern] = [
        re.compile(r"challenges\.cloudflare\.com/turnstile", re.IGNORECASE),
        re.compile(r"data-cf-turnstile", re.IGNORECASE),
        re.compile(r"cf-turnstile", re.IGNORECASE),
        re.compile(r"turnstile\.cloudflare\.com", re.IGNORECASE),
    ]

    # Strong JS challenge signals — only present on actual challenge pages
    JS_STRONG_PATTERNS: List[re.Pattern] = [
        re.compile(r"cf-chl-bypass", re.IGNORECASE),
        re.compile(r"cf_chl_opt", re.IGNORECASE),
        re.compile(r"checking your browser", re.IGNORECASE),
        re.compile(r"just a moment", re.IGNORECASE),
    ]

    # Managed Challenge patterns — challenge-platform script loader is the
    # canonical Cloudflare Managed Challenge marker. This pattern fires when
    # CF headers confirm origin (is_cloudflare=True) AND the page is small
    # (<MAX_CHALLENGE_PAGE_SIZE) or has a known challenge title. The CF-header
    # gate alone is insufficient: cf-ray is present on ALL Cloudflare-proxied
    # responses, including real content pages that passively load the
    # challenge-platform script as a failsafe. The page-size gate excludes
    # those large real pages — genuine Managed Challenge pages are 5–50KB.
    # Note: no status-code gate (unlike JS_WEAK_PATTERNS) because Managed
    # Challenge pages legitimately return HTTP 200.
    MANAGED_CHALLENGE_PATTERNS: List[re.Pattern] = [
        re.compile(r"challenge-platform", re.IGNORECASE),
    ]

    # Weak JS signals — present on ALL CF-protected sites (cookies, scripts).
    # These alone do NOT indicate a challenge. Only valid when combined with
    # a challenge page title or small page size.
    # NOTE: challenge-platform is NOT listed here — it is handled by the
    # MANAGED_CHALLENGE_PATTERNS block above, which applies the CF-header gate.
    JS_WEAK_PATTERNS: List[re.Pattern] = [
        re.compile(r"_cf_chl", re.IGNORECASE),
        re.compile(r"__cf_bm", re.IGNORECASE),
        re.compile(r"cf_clearance", re.IGNORECASE),
        re.compile(r"ray id:", re.IGNORECASE),
    ]

    # Titles that confirm a CF challenge page (not real content)
    #
    # This is a hand-maintained mirror of
    # ``shared/detection/providers/cloudflare.py::CloudflareProvider.CHALLENGE_TITLES``.
    # ``detect-vendor`` is a separately published package (its own PyPI
    # distribution, own import root) and cannot import the monorepo's
    # ``shared/`` package at runtime, so this list cannot be derived — it must
    # be kept in sync by hand. ``shared/detection/tests/test_detect_vendor_challenge_titles_parity.py``
    # source-scans both files on every CI run and fails if this list drifts
    # behind the canonical one again (#31994).
    CHALLENGE_TITLES: List[str] = [
        "just a moment",
        "attention required",
        "please wait",
        "one more step",
        "checking your browser",
        "access denied",
        # Newer Cloudflare Managed Challenge / Turnstile interstitial titles
        # (#30208 / ALT-51) — observed on coppermind.net and shopier.com
        # billing as false successes because neither phrase was in this list.
        "performing security verification",
        "verifying you are human",
    ]

    # Max page size for a real CF challenge page. Genuine CF challenge pages
    # are 5-50KB. Any response >60KB with weak-only signals is real content.
    MAX_CHALLENGE_PAGE_SIZE = 60000

    # Block markers (used with 403 status)
    BLOCK_MARKERS: List[str] = [
        "blocked",
        "access denied",
        "sorry, you have been blocked",
    ]

    def __init__(self):
        super().__init__(name="cloudflare", priority=100)

    def _has_challenge_title(self, html: str) -> bool:
        """Check if <title> contains a known CF challenge page title."""
        match = _TITLE_RE.search(html)
        if not match:
            return False
        title = match.group(1).strip().lower()
        return any(ct in title for ct in self.CHALLENGE_TITLES)

    def _extract_turnstile_variant(self, html: str) -> Optional[str]:
        """Extract the Turnstile widget interaction variant from the page HTML.

        Cloudflare Turnstile exposes the interaction mode via the
        ``data-execution`` and ``data-appearance`` attributes on the widget
        container element (``<div class="cf-turnstile" ...>`` or
        ``<div data-cf-turnstile ...>``).  These attributes are set by the
        site owner when embedding the widget.

        ``data-execution`` values:
        - ``"render"`` — CF auto-solves at render time (non-interactive).
          The cf_clearance cookie typically appears within 1-2 seconds.
        - ``"execute"`` — CF requires a user gesture (interactive checkbox).

        ``data-appearance`` values:
        - ``"always"`` — widget is always visible (interactive or managed).
        - ``"interaction-only"`` — widget appears only if interaction needed.
        - ``"execute"`` — older syntax equivalent to data-execution="execute".

        When neither attribute is present the variant is unknown.

        Returns the variant string (``"render"``, ``"execute"``, ``"always"``,
        ``"interaction-only"``) or ``None`` when the widget element is absent
        or attributes cannot be parsed.
        """
        # Match <div class="cf-turnstile" ...> or <div data-cf-turnstile ...>
        # Captures everything up to the closing >
        widget_match = _TURNSTILE_WIDGET_RE.search(html)
        if not widget_match:
            return None

        widget_tag = widget_match.group(0)

        # Try data-execution first (most specific)
        exec_match = _TURNSTILE_EXECUTION_RE.search(widget_tag)
        if exec_match:
            return exec_match.group(1).lower()

        # Fall back to data-appearance
        appear_match = _TURNSTILE_APPEARANCE_RE.search(widget_tag)
        if appear_match:
            return appear_match.group(1).lower()

        return None

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect Cloudflare challenges."""
        # Check headers for Cloudflare presence
        cf_ray = self._get_header(headers, "cf-ray")
        server = self._get_header(headers, "server")
        is_cloudflare = bool(cf_ray) or "cloudflare" in server.lower()

        # Check Turnstile first (highest priority within Cloudflare).
        # Also extract the widget variant (data-execution / data-appearance)
        # and surface it in the DetectionResult so a caller can adjust its
        # interaction strategy (e.g. skip checkbox click for non-interactive).
        pattern = self._check_patterns(html, self.TURNSTILE_PATTERNS)
        if pattern:
            variant = self._extract_turnstile_variant(html)
            extra: dict = {}
            if variant is not None:
                extra["turnstile_variant"] = variant
            return self._make_result(
                ChallengeType.CLOUDFLARE_TURNSTILE,
                confidence=0.95,
                pattern=pattern,
                **extra,
            )

        # Check block page FIRST — WAF block pages (403 + "Sorry, you have
        # been blocked") must be detected before ANY challenge pattern because
        # CF injects challenge-platform scripts and uses titles like "Attention
        # Required!" on block pages too.  Without this gate, the managed-
        # challenge or weak-JS checks fire first and misclassify the block as a
        # solvable challenge.
        if is_cloudflare and status_code == 403:
            html_lower = html.lower()
            for marker in self.BLOCK_MARKERS:
                if marker in html_lower:
                    return self._make_result(
                        ChallengeType.CLOUDFLARE_BLOCKED,
                        confidence=0.85,
                        solvable=False,
                        status=str(status_code),
                        server=server,
                    )

        # Strong JS challenge signals — definitive, fire immediately
        pattern = self._check_patterns(html, self.JS_STRONG_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.CLOUDFLARE_JS,
                confidence=0.9,
                pattern=pattern,
            )

        # Managed Challenge — challenge-platform in body + CF headers + page-size
        # corroboration. CF headers alone are insufficient: cf-ray is set on ALL
        # Cloudflare-proxied responses, including real content pages that load
        # challenge-platform as a passive failsafe. The page-size gate prevents
        # false positives on those large pages — genuine Managed Challenge pages
        # are 5–50KB. A known challenge title is also accepted as corroboration
        # for edge cases where a small challenge page lacks the header gate.
        # No status-code gate here (unlike JS_WEAK_PATTERNS): Managed Challenge
        # pages legitimately serve the challenge at HTTP 200.
        pattern = self._check_patterns(html, self.MANAGED_CHALLENGE_PATTERNS)
        if pattern and is_cloudflare:
            is_small_page = len(html) < self.MAX_CHALLENGE_PAGE_SIZE
            has_challenge_title = self._has_challenge_title(html)
            if has_challenge_title or is_small_page:
                return self._make_result(
                    ChallengeType.CLOUDFLARE_MANAGED_CHALLENGE,
                    confidence=0.85,
                    pattern=pattern,
                    corroborated_by="title" if has_challenge_title else "size",
                )

        # Weak JS signals — require corroboration (challenge title or small page)
        pattern = self._check_patterns(html, self.JS_WEAK_PATTERNS)
        if pattern:
            is_small_page = len(html) < self.MAX_CHALLENGE_PAGE_SIZE
            has_challenge_title = self._has_challenge_title(html)

            if has_challenge_title or (is_small_page and status_code in (403, 503)):
                return self._make_result(
                    ChallengeType.CLOUDFLARE_JS,
                    confidence=0.85,
                    pattern=pattern,
                    corroborated_by="title" if has_challenge_title else "size+status",
                )
            # Weak signal on a large page with non-challenge title = not a challenge

        # Check rate limit (429 with Cloudflare headers)
        if status_code == 429 and is_cloudflare:
            return self._make_result(
                ChallengeType.CLOUDFLARE_RATE_LIMIT,
                confidence=0.9,
                retry_after=self._get_header(headers, "retry-after", "60"),
            )

        return no_challenge()
