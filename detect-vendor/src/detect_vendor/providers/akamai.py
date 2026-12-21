"""Akamai Bot Manager and WAF detection provider."""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider

# Akamai CPR (cookie-protection) 403 error page marker: the static edge page
# carries ``page_name`` metadata "CPR 403 ERROR". Per-request evidence only.
_CPR_PAGE_RE = re.compile(
    r"page_name[\"'\s:=]+cpr\s+403\s+error",
    re.IGNORECASE,
)

# Akamai WAF reference error pattern: "XX.XXXXX.XXXXXXXXXX.XXXXXXXX"
_WAF_REF_ERROR_RE = re.compile(
    r"reference\s+error[:\s]*[\da-f]+\.[\da-f]+\.[\da-f]+\.[\da-f]+",
    re.IGNORECASE,
)


class AkamaiProvider(BaseProvider):
    """Detects Akamai Bot Manager challenges and WAF blocks.

    Distinguishes between:
    - Bot Manager: sensor scripts, _abck cookie, JS challenge
    - WAF: static 403 block page, /WAFfailoverassets/, hard block
    """

    # Bot Manager specific patterns (Akamai cookie and script markers).
    # These are definitive Akamai Bot Manager signals — all are Akamai-exclusive
    # identifiers that cannot appear in legitimate content pages. sensor_data is
    # intentionally excluded: it is a generic JS variable name used in IoT,
    # analytics, and general-purpose libraries and fires on content pages that
    # merely discuss those topics (false positive on WAF comparison articles).
    # The _abck/ak_bmsc/bm_* cookie markers uniquely identify Akamai Bot Manager
    # and are sufficient without sensor_data.
    BOT_MANAGER_PATTERNS: List[re.Pattern] = [
        re.compile(r"_abck", re.IGNORECASE),
        re.compile(r"ak_bmsc", re.IGNORECASE),
        re.compile(r"bm_sz", re.IGNORECASE),
        re.compile(r"bm_sv", re.IGNORECASE),
        re.compile(r"bm_mi", re.IGNORECASE),
        re.compile(r"akamai bot manager", re.IGNORECASE),
    ]

    # WAF block page indicators
    WAF_INDICATORS: List[str] = [
        "waffailoverassets",
    ]

    # Multilingual WAF block phrases used by Akamai WAF on European
    # e-commerce sites.
    #
    # Akamai WAF deliberately returns HTTP 200 on challenge pages to
    # defeat retry logic that only retries 4xx responses. These phrases are
    # unique to Akamai-generated block pages and cannot appear in real product
    # or listing pages. Checked at all status codes including 200.
    MULTILINGUAL_WAF_PHRASES: List[str] = [
        # French
        "problème de sécurité a été automatiquement détecté",
        "nous ne pouvons pas vous laisser accéder",
        "empêcher les robots d'accéder",
        # German
        "sicherheitsproblem wurde automatisch erkannt",
        "wir können sie nicht auf unsere website",
        # Spanish
        "problema de seguridad detectado automáticamente",
        "no podemos permitirle acceder",
        # Italian
        "problema di sicurezza rilevato automaticamente",
    ]

    def __init__(self):
        super().__init__(name="akamai", priority=80)

    def _is_waf_block(
        self, html: str, headers: Dict[str, str], status_code: int = 0
    ) -> bool:
        """Check if the page is an Akamai WAF block (not Bot Manager).

        WAF blocks are static 403 pages served from Akamai edge storage.
        They have no sensor scripts and no _abck cookie setup.
        """
        html_lower = html.lower()

        # /WAFfailoverassets/ path in HTML — definitive WAF indicator
        if any(indicator in html_lower for indicator in self.WAF_INDICATORS):
            return True

        # Reference Error ID format unique to Akamai WAF
        if _WAF_REF_ERROR_RE.search(html_lower):
            return True

        # AkamaiNetStorage is Akamai file storage and serves ordinary pages
        # (#44688): the header only counts together with block evidence, a 403
        # or a multilingual block phrase in the body.
        server = headers.get("server", "") or headers.get("Server", "")
        if "akamainetstorage" in server.lower() and (
            status_code == 403 or self._has_multilingual_block_phrase(html_lower)
        ):
            return True

        return False

    @staticmethod
    def _is_cpr_block(html: str, headers: Dict[str, str]) -> bool:
        """True when the page carries the CPR 403 error-page marker.

        Only the ``page_name`` marker is CPR-specific.  ``x-reference-error``
        is sent on every Akamai reference-error page, including genuine
        IP-reputation blocks, so the header alone never classifies (#34791).
        """
        return bool(_CPR_PAGE_RE.search(html))

    def _has_bot_manager_signals(self, html: str) -> bool:
        """Check if the page has actual Bot Manager sensor signals.

        Bot Manager pages include sensor scripts that set _abck cookies.
        WAF pages do NOT have these — they are static HTML.
        """
        pattern = self._check_patterns(html, self.BOT_MANAGER_PATTERNS)
        return pattern is not None

    def _has_multilingual_block_phrase(self, html_lower: str) -> Optional[str]:
        """Check if the page contains a multilingual Akamai WAF block phrase.

        Akamai WAF returns HTTP 200 on challenge pages for European
        locales (French, German, Spanish, Italian). These phrases are unique
        to Akamai-generated block pages and cannot appear in real product or
        listing pages.

        Args:
            html_lower: Lower-cased response HTML body.

        Returns:
            The matched phrase if found, else None.
        """
        for phrase in self.MULTILINGUAL_WAF_PHRASES:
            if phrase in html_lower:
                return phrase
        return None

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect Akamai challenges, distinguishing WAF from Bot Manager."""
        # Check for WAF block first — WAF pages contain "akamai" substrings
        # that would false-match as Bot Manager signals without this guard.
        if self._is_waf_block(html, headers, status_code):
            return self._make_result(
                ChallengeType.AKAMAI_WAF,
                confidence=0.95,
                # Keep the legacy pattern string: tier policy, stack detector,
                # cortex and the census key on exact "akamai_waf_block". CPR
                # evidence rides in details["cpr_block"] instead (#34819).
                pattern="akamai_waf_block",
                solvable=False,
                cpr_block=self._is_cpr_block(html, headers),
            )

        # Check for Bot Manager specific signals (sensor scripts, cookies)
        if self._has_bot_manager_signals(html):
            return self._make_result(
                ChallengeType.AKAMAI,
                confidence=0.9,
                pattern=self._check_patterns(html, self.BOT_MANAGER_PATTERNS),
            )

        # Check for multilingual Akamai WAF block phrases — fires on HTTP 200.
        # Akamai WAF deliberately returns 200 on block pages for European locales
        # to defeat retry logic that only retries 4xx responses. These phrases
        # are unique to Akamai WAF block pages (not plausible in real product or
        # listing pages) and indicate a static WAF block, not a Bot Manager
        # sensor challenge — classified as AKAMAI_WAF (not AKAMAI).
        html_lower = html.lower()
        multilingual_phrase = self._has_multilingual_block_phrase(html_lower)
        if multilingual_phrase:
            return self._make_result(
                ChallengeType.AKAMAI_WAF,
                confidence=0.88,
                pattern="akamai_multilingual_block",
                solvable=False,
            )

        return no_challenge()
