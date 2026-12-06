"""#42000: Python SDK geocode() posts to /api/v1/geocode and returns typed candidates."""

import json

import httpx
import pytest

from alterlab import AlterLab

BODY = {
    "query": "q",
    "candidates": [
        {
            "name": "Indiranagar Metro",
            "address": None,
            "lat": 12.97,
            "lng": 77.64,
            "confidence": 0.9,
            "source": "nominatim",
            "source_url": "https://nominatim.example/1",
            "corroborated_by": [],
        }
    ],
    "sources_tried": ["nominatim"],
    "billing": {
        "charged_microcents": 1,
        "refunded_microcents": 0,
        "billed_microcents": 1,
    },
}


def _client(seen):
    client = AlterLab(api_key="sk_test_dummy")

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=BODY)

    client.client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )
    return client


@pytest.mark.asyncio
async def test_geocode_sends_bias_fields_and_returns_candidates():
    seen = []
    client = _client(seen)
    res = await client.geocode(
        "opposite metro", near=(12.9, 77.6), city="Bangalore", country="in"
    )
    assert seen[0].method == "POST" and seen[0].url.path == "/api/v1/geocode"
    assert json.loads(seen[0].content) == {
        "query": "opposite metro",
        "max_results": 5,
        "near": {"lat": 12.9, "lng": 77.6},
        "city": "Bangalore",
        "country": "in",
    }
    assert res["candidates"][0]["lat"] == 12.97


@pytest.mark.asyncio
async def test_geocode_omits_unset_fields():
    seen = []
    await _client(seen).geocode("x", near={"lat": 1, "lng": 2})
    body = json.loads(seen[0].content)
    assert body == {"query": "x", "max_results": 5, "near": {"lat": 1, "lng": 2}}


def test_sync_wrapper_exposes_geocode():
    from alterlab import AlterLabSync

    assert callable(getattr(AlterLabSync, "geocode", None))
