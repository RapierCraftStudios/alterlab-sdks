"""Core types for anti-bot vendor detection.

Defines the canonical types used across all detection providers:
- ChallengeType: Enum of all known anti-bot challenge/protection types
- DetectionResult: Detection result dataclass
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class ChallengeType(Enum):
    """Known anti-bot challenge and protection types.

    Values are lowercase strings for JSON serialization compatibility.
    """

    NONE = "none"

    # Cloudflare
    CLOUDFLARE_JS = "cloudflare_js"
    CLOUDFLARE_TURNSTILE = "cloudflare_turnstile"
    CLOUDFLARE_MANAGED_CHALLENGE = "cloudflare_managed_challenge"
    CLOUDFLARE_BLOCKED = "cloudflare_blocked"
    CLOUDFLARE_RATE_LIMIT = "cloudflare_rate_limit"

    # DataDome
    DATADOME = "datadome"

    # PerimeterX (HUMAN)
    PERIMETERX = "perimeterx"
    PERIMETERX_HOLD_BUTTON = "perimeterx_hold_button"
    PERIMETERX_CAPTCHA = "perimeterx_captcha"

    # Akamai Bot Manager
    AKAMAI = "akamai"

    # Akamai WAF (static block page)
    AKAMAI_WAF = "akamai_waf"

    # Akamai Edge static 403 "Page Unavailable" deny. Identity-sensitive (varies
    # with the client TLS/HTTP2 impersonation profile on the same egress IP),
    # so it is not an IP-reputation class. Mirrors shared.detection.core.types.
    AKAMAI_EDGE_DENY = "akamai_edge_deny"

    # Kasada
    KASADA = "kasada"

    # Shape Security (F5)
    SHAPE = "shape"

    # Imperva/Incapsula
    IMPERVA = "imperva"
    IMPERVA_JS_REQUIRED = "imperva_js"
    IMPERVA_SOFT_BLOCK = "imperva_soft"

    # Radware Bot Manager / ShieldSquare
    RADWARE = "radware"

    # Alibaba Baxia (AWSC)
    ALIBABA_BAXIA = "alibaba_baxia"

    # AWS WAF Bot Control
    AWS_WAF = "aws_waf"

    # Wordfence (WordPress WAF plugin)
    WORDFENCE = "wordfence"

    # Warden origin challenge (small Next.js shell loading /wardenAsset/)
    WARDEN = "warden"

    # Fastly CDN — IP reputation block
    FASTLY_IP_BLOCK = "fastly_ip_block"

    # Fastly/Varnish edge client-identity rejection: 403 JSON body with
    # reason "challenge" (the edge judged the client identity, not the IP)
    FASTLY_CLIENT_IDENTITY = "fastly_client_identity"

    # CAPTCHAs
    RECAPTCHA = "recaptcha"
    HCAPTCHA = "hcaptcha"
    FUNCAPTCHA = "funcaptcha"
    GEETEST = "geetest"
    CAPTCHA_GENERIC = "captcha"

    # Generic blocks
    RATE_LIMIT = "rate_limit"
    ACCESS_DENIED = "access_denied"
    BLOCKED = "blocked"
    TLS_FINGERPRINT = "tls_fingerprint"

    # Search engine specific
    GOOGLE_JS = "google_js"
    GOOGLE_CONSENT = "google_consent"
    BING_CAPTCHA = "bing_captcha"

    # Soft block (semantic detection)
    SOFT_BLOCK = "soft_block"

    # JS-only SPA skeleton: page requires JS execution to render
    JS_RENDER_REQUIRED = "js_render_required"

    # Browser/Chromium network error page (DNS failure, connection refused, etc.)
    BROWSER_ERROR = "browser_error"

    # Unknown challenge
    UNKNOWN = "unknown"


@dataclass
class DetectionResult:
    """Detection result from a provider scan.

    Attributes:
        detected: Whether an anti-bot vendor was detected
        challenge_type: The type of protection detected
        confidence: Detection confidence (0.0 to 1.0)
        provider: Which provider detected this
        solvable: Whether this protection can potentially be worked around
        details: Additional detection details (patterns, headers, etc.)
        signals: List of detection signals
    """

    detected: bool
    challenge_type: ChallengeType
    confidence: float
    provider: str = ""
    solvable: bool = True
    details: Dict[str, Any] = field(default_factory=dict)
    signals: List[str] = field(default_factory=list)

    # Backward compatibility aliases
    @property
    def is_challenged(self) -> bool:
        """Alias for detected."""
        return self.detected


def no_challenge() -> DetectionResult:
    """Factory for no-challenge result."""
    return DetectionResult(
        detected=False,
        challenge_type=ChallengeType.NONE,
        confidence=0.0,
        solvable=True,
    )
