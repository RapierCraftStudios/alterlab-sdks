"""Shape Security (F5) challenge detection provider."""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider

# Maximum body size (bytes) for a Shape Security block response.
# Shape block pages are bare-minimum HTML (50-200 bytes) or empty.  Normal
# F5-load-balanced pages that return 403 for other reasons (e.g., geographic
# restriction, auth error) include a fuller error body.  A 1 KB ceiling keeps
# the compound-signal specific to Shape's minimal block pages without firing on
# real F5 infrastructure 403 responses that happen to include error body text.
_SHAPE_BLOCK_MAX_BODY_SIZE = 1000


class ShapeProvider(BaseProvider):
    """Detects Shape Security (F5) challenges.

    Two detection paths:

    1. **Sensor-script path** (existing): HTML body contains Shape sensor-script
       markers (_imp_, __imp, shape.io, shapedet).  These appear when Shape's
       sensor JS is served inline on a successful page load.  Confidence 0.85.

    2. **HTTP block path**: Shape block responses carry F5 BIG-IP
       infrastructure headers but have a bare/empty body with no sensor-script
       markers.  Detection requires a compound signal to avoid false-positives on
       generic F5-load-balanced infrastructure:

       - 403 block: F5 BIG-IP header + status 403 + body <= 1 KB
       - 302 block redirect: F5 BIG-IP header + status 302 + Location ending
         in /blocked or /denied

       F5 BIG-IP is also used as a general-purpose load balancer, so the header
       alone is insufficient.  The body-size gate and status-code requirement
       make the signal specific to Shape's minimal block responses.

    Note: ___utmvc is Imperva, not Shape. Shape uses _imp_ patterns.
    """

    # Shape detection patterns.
    # f5.com is intentionally excluded: it is an infrastructure domain that appears
    # on any page served by or discussing F5 load balancers, CDN, or networking
    # products — including content pages comparing WAF vendors, F5 documentation
    # links, and telemetry from F5-balanced sites. The _imp_/__imp cookie markers
    # and shape.io/shapedet identifiers uniquely identify Shape Security challenge
    # pages without false-positives on F5 infrastructure references.
    PATTERNS: List[re.Pattern] = [
        re.compile(r"_imp_", re.IGNORECASE),
        re.compile(r"__imp", re.IGNORECASE),
        re.compile(r"shape\.io", re.IGNORECASE),
        # shapedet is a JavaScript variable name injected into the page HTML when Shape
        # Security's sensor script is active.  It is an HTML presence-detection marker
        # only — not a cookie name or sensor POST path.
        re.compile(r"shapedet", re.IGNORECASE),
    ]

    def __init__(self):
        super().__init__(name="shape", priority=65)

    def _is_f5_bigip(self, headers: Dict[str, str]) -> bool:
        """Return True if any F5 BIG-IP infrastructure header is present.

        F5 BIG-IP deployments set one or more of:
        - server: big-ip  (BIG-IP serving the response directly)
        - x-via: BIG-IP   (BIG-IP as reverse proxy in the path)
        - x-f5-ingress-via (F5 load balancer — value varies)

        Header keys are pre-lowercased by the orchestrator before providers
        are called. Values are checked case-insensitively because BIG-IP
        header values vary by firmware version (e.g. "BIG-IP" vs "big-ip").
        """
        server = headers.get("server", "").lower()
        if "big-ip" in server:
            return True

        x_via = headers.get("x-via", "").lower()
        if "big-ip" in x_via:
            return True

        # x-f5-ingress-via is present on any F5-load-balanced ingress — its value
        # varies by deployment; existence alone is a sufficient signal.
        if "x-f5-ingress-via" in headers:
            return True

        return False

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect Shape Security challenges."""
        # Path 1: sensor-script markers in HTML body (existing detection).
        # Fires on successful page loads where Shape's sensor JS is inlined.
        pattern = self._check_patterns(html, self.PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.SHAPE,
                confidence=0.85,
                pattern=pattern,
            )

        # Path 2: HTTP-level block response detection via F5 BIG-IP headers.
        # Shape Security runs on F5 BIG-IP infrastructure.  Block responses
        # are bare minimal HTML (or empty) with no sensor-script markers.
        # Guard: require F5 BIG-IP header presence before any status-code check
        # so non-F5 403s are never incorrectly attributed to Shape.
        if not self._is_f5_bigip(headers):
            return no_challenge()

        # Sub-path 2a: 403 block — F5 BIG-IP header + 403 + minimal body.
        # Normal F5 403 responses (geographic block, auth error) include a
        # richer HTML error body; Shape's bare block page is <= 1 KB.
        if status_code == 403 and len(html) <= _SHAPE_BLOCK_MAX_BODY_SIZE:
            return self._make_result(
                ChallengeType.SHAPE,
                confidence=0.75,
                solvable=False,
                detection_path="header_block_403",
                f5_header_present=True,
            )

        # Sub-path 2b: 302 redirect to block URL — F5 BIG-IP header + 302
        # + Location ending in /blocked or /denied.
        # Shape uses /blocked and /denied as the redirect target for bot
        # management block actions on F5 BIG-IP deployments.
        if status_code == 302:
            location = headers.get("location", "").lower()
            # Split on "?" to strip query parameters before path suffix check.
            location_path = location.split("?")[0]
            if location_path.endswith("/blocked") or location_path.endswith("/denied"):
                return self._make_result(
                    ChallengeType.SHAPE,
                    confidence=0.70,
                    solvable=False,
                    detection_path="header_redirect_blocked",
                    f5_header_present=True,
                    redirect_location=location,
                )

        return no_challenge()
