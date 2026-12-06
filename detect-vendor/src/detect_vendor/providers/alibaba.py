"""Alibaba Baxia (AWSC) challenge detection provider."""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider


class AlibabaBaxiaProvider(BaseProvider):
    """Detects Alibaba/AliExpress Baxia (AWSC) anti-bot challenges.

    Alibaba uses a "sufei-punish" system which returns HTTP 200 with a CAPTCHA
    page. This is used across alibaba.com, aliexpress.com, and related sites.
    """

    # Alibaba Baxia detection patterns
    PATTERNS: List[re.Pattern] = [
        re.compile(r"punish-component", re.IGNORECASE),
        re.compile(r"sufei-punish", re.IGNORECASE),
        re.compile(r"awsc\.js", re.IGNORECASE),
        re.compile(r"AWSC/CAPTCHA", re.IGNORECASE),
        re.compile(r"baxia-icbu", re.IGNORECASE),
        re.compile(r"alicdn\.com/sd/punish", re.IGNORECASE),
        re.compile(r"captcha-delivery\.com.*alibaba", re.IGNORECASE),
        re.compile(r"sufeipunish", re.IGNORECASE),
    ]

    def __init__(self):
        super().__init__(name="alibaba_baxia", priority=70)

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect Alibaba Baxia challenges."""
        pattern = self._check_patterns(html, self.PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.ALIBABA_BAXIA,
                confidence=0.95,
                pattern=pattern,
            )

        return no_challenge()
