"""Fastly/Varnish provider tests for the standalone package (#34987).

Mirrors shared/detection/providers/tests/test_fastly.py: the two provider
copies must classify the same inputs identically.
"""

import pytest

from detect_vendor.providers.fastly import FastlyProvider
from detect_vendor.types import ChallengeType

CHALLENGE_BODY = '{"error":{"code":403,"reason":"challenge"}}'
FORBIDDEN_BODY = '{"error": {"code": 403, "reason": "forbidden" }}'
VARNISH = {"server": "Varnish"}
FASTLY_EDGE = {**VARNISH, "x-served-by": "cache-lcy-egll1830028-LCY"}


@pytest.mark.parametrize("headers", [VARNISH, FASTLY_EDGE], ids=["no-x-served-by", "x-served-by"])
def test_reason_challenge_is_client_identity(headers):
    result = FastlyProvider().detect(CHALLENGE_BODY, 403, headers)
    assert result.detected
    assert result.challenge_type == ChallengeType.FASTLY_CLIENT_IDENTITY
    assert result.solvable is True


@pytest.mark.parametrize("headers", [VARNISH, FASTLY_EDGE], ids=["no-x-served-by", "x-served-by"])
def test_reason_forbidden_is_unattributed_deny(headers):
    result = FastlyProvider().detect(FORBIDDEN_BODY, 403, headers)
    assert result.challenge_type == ChallengeType.FASTLY_IP_BLOCK
    assert result.solvable is False
    # #35603: "Forbidden" carries no IP evidence; do not claim one.
    assert result.details["block_type"] == "fastly_forbidden"


def test_header_only_shape_is_ip_block():
    result = FastlyProvider().detect("<html>x</html>", 403, FASTLY_EDGE)
    assert result.challenge_type == ChallengeType.FASTLY_IP_BLOCK


@pytest.mark.parametrize("reason", ["invalid token", "blocked", "Unauthorized", ""])
def test_unknown_reason_without_edge_header_does_not_match(reason):
    # #35268: generic Varnish JSON 403 (no x-served-by) is not a Fastly verdict.
    body = '{"error":{"code":403,"reason":"%s"}}' % reason
    assert not FastlyProvider().detect(body, 403, VARNISH).detected


def test_unknown_reason_with_edge_header_is_ip_block():
    body = '{"error":{"code":403,"reason":"invalid token"}}'
    result = FastlyProvider().detect(body, 403, FASTLY_EDGE)
    assert result.challenge_type == ChallengeType.FASTLY_IP_BLOCK


def test_200_and_generic_varnish_do_not_fire():
    provider = FastlyProvider()
    assert not provider.detect(CHALLENGE_BODY, 200, VARNISH).detected
    assert not provider.detect("<html>403</html>", 403, VARNISH).detected
    assert not provider.detect("", 403, VARNISH).detected
    assert not provider.detect(CHALLENGE_BODY, 403, {"server": "nginx"}).detected


def test_enum_values_match_shared_copy():
    pytest.importorskip("structlog")  # the repo-level `shared` package needs it
    from shared.detection.core.types import ChallengeType as SharedChallengeType

    assert (
        ChallengeType.FASTLY_CLIENT_IDENTITY.value
        == SharedChallengeType.FASTLY_CLIENT_IDENTITY.value
    )
