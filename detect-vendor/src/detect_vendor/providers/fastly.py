"""Fastly CDN / Varnish edge 403 deny detection provider.

Fastly uses Varnish as its core caching/routing engine. A Fastly edge that
denies a request can answer HTTP 403 with a small JSON error body:

    {"error": {"code": 403, "reason": "Forbidden"}}

There is no JS challenge or CAPTCHA. The ``Forbidden`` reason carries no
attribution: nothing in the response says *why* the edge denied the request.
It was originally assumed to be a datacenter-IP reputation verdict (#25311),
but production evidence contradicts that (#35603): api.sofascore.com answers
this exact envelope to every client and egress tried (residential, non-prod
IPs, bare curl, real Chrome, every curl_cffi profile, T4). The verdict is
therefore classified as ``FASTLY_IP_BLOCK`` only for label compatibility
(persisted ``detected_antibot`` / terminal-policy key) with
``block_type="fastly_forbidden"``; it is NOT IP-reputation evidence and must
never feed IP/ASN reputation (see ``shared.detection.core.evidence``).

The same Varnish edge also serves a *client-identity* verdict with the same
JSON envelope but ``reason: "challenge"`` (#34987), e.g. when the request's
Chrome User-Agent is below the edge's rolling version floor. That is not an IP
verdict: it is classified as ``FASTLY_CLIENT_IDENTITY`` (non-terminal, the
remedy is a coherent current identity, not a new egress IP).

Detection strategy:
1. Require HTTP 403 status — Fastly edge denies are always 403, NEVER 200.
   Legitimate Varnish-fronted sites return 200 for real content. Firing on
   200 would produce false positives for every cache hit on Varnish-backed CDNs.
2. Require ``server: varnish`` header (Fastly's Varnish layer identifies itself).
3. Require EITHER the ``x-served-by`` header (Fastly edge node identifier —
   not present on generic Varnish installations) OR the exact JSON error
   envelope ``{"error": {"code": 403, "reason": "<str>"}}`` as the whole body.
   Some Varnish edges (e.g. api.sofascore.com) omit ``x-served-by``/``via``
   entirely, so the strict envelope shape is the second admissible signal —
   but only with a known Fastly ``reason`` (``forbidden``/``challenge``). The
   ``{"error": {"code", "reason"}}`` shape is generic; a self-hosted Varnish
   API answering ``reason: "invalid token"`` is not a Fastly verdict (#35268).
   Bare ``server: varnish`` + 403 with any other body never matches.

False-positive protection:
- Status 200 is explicitly excluded — real Varnish-fronted pages return 200.
- Bare ``server: varnish`` alone is insufficient — other Varnish deployments
  (self-hosted, non-Fastly CDNs) use the same server header. The ``x-served-by``
  header is Fastly-specific and narrows the match.
"""

import json
from typing import Dict, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider


class FastlyProvider(BaseProvider):
    """Detects Fastly CDN edge 403 denies (HTTP 403 + Varnish headers).

    Fastly blocks manifest as HTTP 403 responses with two vendor-specific
    headers: ``server: varnish`` (Fastly's Varnish caching layer) and
    ``x-served-by`` (Fastly edge node identifier). The response body is a
    small JSON error payload rather than an HTML challenge page.

    This provider only parses the body to read the ``reason`` of Fastly's strict
    JSON error envelope; it never pattern-matches arbitrary content.

    Only fires on HTTP 403. HTTP 200 responses from Varnish-fronted sites are
    never flagged — they are legitimate cache hits.
    """

    # Fastly edge node identifier header — not present on generic Varnish installs.
    # Value is the Fastly edge PoP hostname (e.g. "cache-lcy-egll1830028-LCY").
    FASTLY_EDGE_HEADER = "x-served-by"

    # Varnish server identification header — present on all Fastly edges.
    VARNISH_SERVER_HEADER = "server"
    VARNISH_SERVER_VALUE = "varnish"

    # Strict JSON envelope: the body must be a tiny object, nothing else.
    _MAX_ENVELOPE_BYTES = 512
    # ``reason`` values (the orchestrator lowercases the body).
    _REASON_CLIENT_IDENTITY = "challenge"
    _REASON_FORBIDDEN = "forbidden"
    # Without the x-served-by edge header, only these reasons attribute the
    # envelope to Fastly; any other reason is a generic Varnish/API 403.
    _HEADERLESS_FASTLY_REASONS = frozenset({_REASON_CLIENT_IDENTITY, _REASON_FORBIDDEN})

    @classmethod
    def _parse_error_envelope(cls, body: str) -> Optional[str]:
        """Return the lowercased ``reason`` of ``{"error": {"code": 403, "reason": ...}}``.

        Returns None unless the body is exactly that envelope (a JSON object
        whose only key is ``error``, itself an object with ``code == 403`` and
        a string ``reason``).
        """
        if not body or len(body) > cls._MAX_ENVELOPE_BYTES:
            return None
        try:
            payload = json.loads(body)
        except (ValueError, TypeError):
            return None
        if not isinstance(payload, dict) or set(payload) != {"error"}:
            return None
        error = payload["error"]
        if not isinstance(error, dict) or error.get("code") != 403:
            return None
        reason = error.get("reason")
        if not isinstance(reason, str):
            return None
        return reason.strip().lower()

    def __init__(self) -> None:
        # Priority 20: lower than established enterprise WAFs (85-100) but above
        # GenericBlockProvider (10). Fastly detection is header/envelope-only and precise
        # enough to run early; no expensive body scanning needed.
        super().__init__(name="fastly", priority=20)

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect Fastly edge 403 denies.

        Fires ONLY on HTTP 403 with server: varnish plus a Fastly signal.
        HTTP 200 Varnish responses are explicitly excluded to prevent
        false positives on legitimate cache hits.

        Args:
            html: Response body (already lowercased by orchestrator; only parsed
                as the strict JSON error envelope)
            status_code: HTTP status code
            headers: Response headers (keys lowercased by orchestrator)
            url: Optional request URL (unused)

        Returns:
            DetectionResult with FASTLY_IP_BLOCK / FASTLY_CLIENT_IDENTITY, or no_challenge()
        """
        # Hard gate: only fire on HTTP 403.
        # Fastly edge denies are always 403. HTTP 200 responses from
        # Varnish-fronted sites (cache hits) must NOT be flagged.
        if status_code != 403:
            return no_challenge()

        # Require server: varnish header.
        server_val = headers.get(self.VARNISH_SERVER_HEADER, "")
        if self.VARNISH_SERVER_VALUE not in server_val.lower():
            return no_challenge()

        reason = self._parse_error_envelope(html)

        # Require a Fastly-specific signal: the x-served-by edge identifier
        # (absent on generic self-hosted Varnish) or, when the edge omits it,
        # the strict JSON error envelope body with a known Fastly reason.
        has_edge_header = self.FASTLY_EDGE_HEADER in headers
        if not has_edge_header and reason not in self._HEADERLESS_FASTLY_REASONS:
            return no_challenge()

        edge_node = headers.get(self.FASTLY_EDGE_HEADER, "")

        if reason == self._REASON_CLIENT_IDENTITY:
            # The edge rejected the client identity (UA/TLS), not the IP.
            return self._make_result(
                ChallengeType.FASTLY_CLIENT_IDENTITY,
                confidence=0.95 if has_edge_header else 0.85,
                solvable=True,
                block_type="fastly_client_identity",
                status=str(status_code),
                reason=reason,
                edge_node=edge_node[:80],
            )

        # Unattributed edge deny (#35603): neither an IP nor a client-identity
        # verdict can be read from the response, so do not claim either.
        return self._make_result(
            ChallengeType.FASTLY_IP_BLOCK,
            confidence=0.95,
            solvable=False,
            block_type="fastly_forbidden",
            status=str(status_code),
            reason=reason or "",
            edge_node=edge_node[:80],  # Truncate for logging safety
        )
