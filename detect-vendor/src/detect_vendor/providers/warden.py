"""Warden origin challenge detection provider.

KEEP IN SYNC with shared/detection/providers/warden.py (parity test:
shared/detection/providers/tests/test_warden.py).

Some origins serve their own bot-check page behind a CDN/WAF edge (observed
behind an Akamai edge). The captured page is:

- HTTP 200, ``server: nginx``, about 11.3 KB
- a Next.js shell whose script/style assets all load from the
  ``/wardenAsset/`` prefix (``/wardenAsset/_next/static/chunks/...``)
- almost no visible text, so without this provider UnifiedDetector falls
  through to the semantic soft-block heuristic (``semantic`` /
  ``unclassified``) and the page is indistinguishable from any thin page.

Detection keys on the ``/wardenAsset/`` asset path, never on the host.

Size guard: ``/wardenAsset/`` is a first-party asset prefix, so a full content
page on the same origin may load the same chunks. Only a small body carrying
the marker is challenge evidence. The guard runs before the substring scan
(same shape as AwsWafProvider's ``_MAX_CHALLENGE_PAGE_SIZE``); 32 KB is about
3x the captured page.
"""

from typing import Dict, Optional, Tuple

from detect_vendor.providers.base import BaseProvider
from detect_vendor.types import ChallengeType, DetectionResult, no_challenge

# Largest body still treated as the challenge shell (captured: ~11.3 KB).
_MAX_CHALLENGE_PAGE_SIZE = 32_000


class WardenProvider(BaseProvider):
    """Detects the Warden origin challenge shell by its asset path prefix."""

    # Lowercased: providers receive the lowercased body.
    ASSET_MARKERS: Tuple[str, ...] = ("/wardenasset/",)

    def __init__(self):
        # Priority 22: a precise body marker, above GenericBlockProvider (10)
        # and below the enterprise WAF providers.
        super().__init__(name="warden", priority=22)

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect the Warden challenge shell (status-agnostic, size-bounded)."""
        if not html or len(html) > _MAX_CHALLENGE_PAGE_SIZE:
            return no_challenge()

        html_lower = html.lower()
        for marker in self.ASSET_MARKERS:
            if marker in html_lower:
                return self._make_result(
                    ChallengeType.WARDEN,
                    confidence=0.9,
                    pattern=marker,
                    # Recoverable by rotating the egress (#40343): the decision
                    # is per exit IP, so the challenge is not a dead end. The
                    # recovery class (ip_reputation) keeps solvers out of it.
                    solvable=True,
                    block_type="warden_origin_challenge",
                    status=str(status_code),
                )

        return no_challenge()
