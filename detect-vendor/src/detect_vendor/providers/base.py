"""Base provider protocol and utilities for vendor detection.

Each provider handles detection for a specific anti-bot system.
Providers are composed by the VendorDetector, not inherited.
"""

import re
from typing import Any, Dict, List, Optional, Protocol, runtime_checkable

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge


@runtime_checkable
class ChallengeProvider(Protocol):
    """Protocol for vendor detection providers.

    Implement this protocol to add detection for new anti-bot systems.
    Providers are stateless and can be composed by the VendorDetector.
    """

    @property
    def name(self) -> str:
        """Provider name for logging and result attribution."""
        ...

    @property
    def priority(self) -> int:
        """Detection priority (higher = checked first)."""
        ...

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect challenges from this provider.

        Args:
            html: Response HTML (already lowercased by orchestrator)
            status_code: HTTP status code
            headers: Response headers (keys lowercased by orchestrator)
            url: Optional URL for context

        Returns:
            DetectionResult with detection details, or no_challenge() if not detected
        """
        ...


class BaseProvider:
    """Base implementation with common utilities.

    Providers can inherit from this for shared functionality.
    All pattern matching and header checking utilities are here.
    """

    def __init__(self, name: str, priority: int = 0):
        """Initialize provider.

        Args:
            name: Provider name for logging
            priority: Detection priority (higher = checked first)
        """
        self._name = name
        self._priority = priority

    @property
    def name(self) -> str:
        return self._name

    @property
    def priority(self) -> int:
        return self._priority

    def _check_patterns(self, text: str, patterns: List[re.Pattern]) -> Optional[str]:
        """Check text against pre-compiled regex patterns.

        Args:
            text: Text to search (should be lowercased)
            patterns: List of pre-compiled regex patterns

        Returns:
            Source string of the first matching pattern, or None
        """
        for pattern in patterns:
            if pattern.search(text):
                return pattern.pattern
        return None

    def _check_keywords(self, text: str, keywords: List[str]) -> Optional[str]:
        """Check text for keyword presence (simple substring match).

        Args:
            text: Text to search (should be lowercased)
            keywords: List of keywords

        Returns:
            First matching keyword or None
        """
        for keyword in keywords:
            if keyword in text:
                return keyword
        return None

    def _check_headers(
        self, headers: Dict[str, str], header_prefixes: List[str]
    ) -> List[str]:
        """Check for headers with given prefixes.

        Args:
            headers: Response headers (keys lowercased)
            header_prefixes: List of header name prefixes to check

        Returns:
            List of matching header names
        """
        matches = []
        for key in headers:
            for prefix in header_prefixes:
                if key.startswith(prefix):
                    matches.append(key)
                    break
        return matches

    def _get_header(self, headers: Dict[str, str], name: str, default: str = "") -> str:
        """Get header value case-insensitively.

        Args:
            headers: Response headers
            name: Header name (will be lowercased)
            default: Default value if not found

        Returns:
            Header value or default
        """
        return headers.get(name.lower(), default)

    def _make_result(
        self,
        challenge_type: ChallengeType,
        confidence: float,
        pattern: Optional[str] = None,
        solvable: bool = True,
        **details: Any,
    ) -> DetectionResult:
        """Create a detection result with common fields.

        Args:
            challenge_type: Type of challenge detected
            confidence: Detection confidence (0.0 to 1.0)
            pattern: Pattern that matched (optional)
            solvable: Whether the challenge can be solved
            **details: Additional details to include

        Returns:
            DetectionResult with all fields populated
        """
        result_details: Dict[str, Any] = {"provider": self.name}
        if pattern:
            result_details["pattern"] = pattern
        result_details.update(details)

        return DetectionResult(
            detected=True,
            challenge_type=challenge_type,
            confidence=confidence,
            provider=self.name,
            solvable=solvable,
            details=result_details,
            signals=[f"provider:{self.name}", f"type:{challenge_type.value}"],
        )
