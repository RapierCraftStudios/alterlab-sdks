"""AWS WAF Bot Control challenge detection provider.

Detection strategy: Combinatorial — both the awswaf.com script URL AND a body
marker (challenge.js script name OR "verifying connection" title text) must be
present before firing. This prevents false positives on pages that merely mention
AWS services in their content.

AWS WAF Bot Control challenge page anatomy:
- Served at HTTP 200 (not 4xx) — defeats naive status-code-only retry logic
- Body is ~5KB: a minimal spinner with a single <script> tag loading challenge.js
- Script URL format: https://{token}.awswaf.com/challenge.js
- Title (before JS runs): "Verifying Connection" or similar
- On resolution: sets aws-waf-token cookie, navigates to real page
- x-amzn-waf-action header may be present when WAF rules fire
"""

from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider

# The canonical awswaf.com script URL prefix — appears as:
#   <script src="https://TOKEN.awswaf.com/challenge.js">
# The TOKEN portion varies per deployment, so we match on the domain suffix only.
_AWSWAF_DOMAIN = "awswaf.com"

# Body markers that confirm an active challenge interstitial — NOT legitimate content.
# "challenge.js" is the script name in the src URL on every AWS WAF challenge page.
# "verifying connection" is the page title text used by AWS WAF challenge pages.
# Either is sufficient when awswaf.com is also present.
_CHALLENGE_BODY_MARKERS: List[str] = [
    "challenge.js",
    "verifying connection",
]

# AWS WAF header that indicates the WAF evaluated and acted on the request.
# Value is set to "CAPTCHA" when AWS WAF Bot Control serves a challenge.
# Not always present — some challenge configurations omit it — so we treat it
# as a corroboration signal rather than a primary detection signal.
_WAF_ACTION_HEADER = "x-amzn-waf-action"

# Max page size for a genuine AWS WAF challenge page.
# AWS WAF challenge pages are minimal (~3–8KB). Pages larger than this threshold
# that happen to reference awswaf.com are almost certainly real pages loading
# AWS SDK scripts (e.g., AWS Amplify, AWS Cognito hosted UI) — not challenge
# interstitials.
_MAX_CHALLENGE_PAGE_SIZE = 15000


class AwsWafProvider(BaseProvider):
    """Detects AWS WAF Bot Control challenge pages.

    The AWS WAF Bot Control interstitial is a minimal HTML page (~5KB) that:
    - Is served at HTTP 200 (defeating naive status-code retry logic)
    - Loads challenge.js from a token-specific awswaf.com subdomain
    - Displays a "Verifying Connection" spinner while JS fingerprinting runs
    - Self-resolves by setting an aws-waf-token cookie and navigating

    Detection requires BOTH:
    1. awswaf.com script domain in body (vendor-specific, never in real content)
    2. challenge.js filename OR "verifying connection" title text

    This combinatorial requirement prevents false positives on legitimate pages
    that use AWS services (e.g., Amplify, Cognito) which also load from
    awswaf.com-adjacent domains.

    Priority 75: between Akamai (80) and AlibabaBaxia (70). AWS WAF Bot Control
    is a common enterprise CDN-layer WAF, warranting a dedicated slot above generic
    block providers.
    """

    def __init__(self) -> None:
        super().__init__(name="aws_waf", priority=75)

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect AWS WAF Bot Control challenge pages.

        Args:
            html: Response HTML (already lowercased by orchestrator)
            status_code: HTTP status code (AWS WAF challenges return 200)
            headers: Response headers (keys lowercased by orchestrator)
            url: Optional URL for context

        Returns:
            DetectionResult with AWS_WAF type if detected, no_challenge() otherwise
        """
        # Fast path: awswaf.com must be present (vendor-specific domain).
        # Absent in all non-WAF pages including pages that use other AWS services.
        if _AWSWAF_DOMAIN not in html:
            return no_challenge()

        # Size gate: real challenge pages are tiny (~3–8KB).
        # Large pages with awswaf.com references are legitimate AWS SDK users.
        if len(html) > _MAX_CHALLENGE_PAGE_SIZE:
            return no_challenge()

        # Combinatorial check: require a body marker confirming active challenge.
        # awswaf.com alone is necessary but not sufficient.
        matched_marker = None
        for marker in _CHALLENGE_BODY_MARKERS:
            if marker in html:
                matched_marker = marker
                break

        if matched_marker is not None:
            # Strong detection: awswaf.com + challenge marker + small page.
            return self._make_result(
                ChallengeType.AWS_WAF,
                confidence=0.95,
                pattern=f"awswaf.com+{matched_marker}",
                solvable=True,
                challenge_type_detail="bot_control_js_challenge",
            )

        # Weak fallback: awswaf.com present, page is tiny, but no challenge.js or
        # title text. Check for x-amzn-waf-action header as corroboration.
        # This catches edge cases where the challenge page omits the title/script name
        # markers (e.g., heavily customised WAF challenge templates).
        #
        # IMPORTANT: Only fire when the WAF action is a challenge-type value.
        # x-amzn-waf-action: ALLOW is set on legitimately served responses that
        # happen to pass through AWS WAF — firing on ALLOW would false-positive on
        # small AWS-hosted pages containing awswaf.com SDK scripts.
        # Only CAPTCHA and CHALLENGE values indicate an active challenge interstitial.
        waf_action = headers.get(_WAF_ACTION_HEADER, "").lower()
        if waf_action in ("captcha", "challenge"):
            return self._make_result(
                ChallengeType.AWS_WAF,
                confidence=0.80,
                pattern=f"awswaf.com+header:{_WAF_ACTION_HEADER}={waf_action}",
                solvable=True,
                challenge_type_detail="bot_control_waf_header",
                waf_action=waf_action,
            )

        return no_challenge()
