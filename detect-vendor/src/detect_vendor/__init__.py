"""detect-vendor: Identify which anti-bot vendor protects a URL.

Works offline on a saved response (``detect_from_response``) or fetches a URL (``detect``).
"""

from detect_vendor.detector import detect, detect_from_response, VendorDetector
from detect_vendor.types import ChallengeType, DetectionResult, no_challenge

__version__ = "0.1.0"

__all__ = [
    "detect",
    "detect_from_response",
    "VendorDetector",
    "ChallengeType",
    "DetectionResult",
    "no_challenge",
]
