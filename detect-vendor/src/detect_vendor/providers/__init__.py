"""Challenge detection providers.

Each provider handles detection for a specific anti-bot system.
"""

from detect_vendor.providers.akamai import AkamaiProvider
from detect_vendor.providers.alibaba import AlibabaBaxiaProvider
from detect_vendor.providers.aws_waf import AwsWafProvider
from detect_vendor.providers.base import BaseProvider, ChallengeProvider
from detect_vendor.providers.captcha import CaptchaProvider
from detect_vendor.providers.cloudflare import CloudflareProvider
from detect_vendor.providers.datadome import DataDomeProvider
from detect_vendor.providers.fastly import FastlyProvider
from detect_vendor.providers.generic import GenericBlockProvider
from detect_vendor.providers.imperva import ImpervaProvider
from detect_vendor.providers.kasada import KasadaProvider
from detect_vendor.providers.perimeterx import PerimeterXProvider
from detect_vendor.providers.radware import RadwareProvider
from detect_vendor.providers.shape import ShapeProvider
from detect_vendor.providers.warden import WardenProvider
from detect_vendor.providers.wordfence import WordfenceProvider

__all__ = [
    # Base
    "BaseProvider",
    "ChallengeProvider",
    # Providers
    "CloudflareProvider",
    "DataDomeProvider",
    "PerimeterXProvider",
    "AkamaiProvider",
    "AwsWafProvider",
    "KasadaProvider",
    "ImpervaProvider",
    "RadwareProvider",
    "AlibabaBaxiaProvider",
    "ShapeProvider",
    "CaptchaProvider",
    "GenericBlockProvider",
    "WordfenceProvider",
    "WardenProvider",
    "FastlyProvider",
    "get_default_providers",
]


def get_default_providers():
    """Get the default list of providers in priority order."""
    return [
        CloudflareProvider(),
        DataDomeProvider(),
        PerimeterXProvider(),
        ImpervaProvider(),
        RadwareProvider(),
        AkamaiProvider(),
        AwsWafProvider(),
        KasadaProvider(),
        AlibabaBaxiaProvider(),
        ShapeProvider(),
        CaptchaProvider(),
        WordfenceProvider(),
        WardenProvider(),
        FastlyProvider(),
        GenericBlockProvider(),
    ]
