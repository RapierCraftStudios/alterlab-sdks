"""#42594: SDK errors must not expose the API key via str/repr/vars/pickle or
``response.request`` headers."""

import pickle

import httpx
import pytest

from alterlab import AlterLab

KEY = "sk_test_SENTINEL_42594_abcdef"


def _client(handler) -> AlterLab:
    client = AlterLab(api_key=KEY, max_retries=1)
    client.client = httpx.AsyncClient(
        base_url=client.base_url,
        headers={"X-API-Key": KEY},
        transport=httpx.MockTransport(handler),
    )
    return client


async def _raised(handler) -> Exception:
    client = _client(handler)
    with pytest.raises(Exception) as info:
        await client._request_with_retry("POST", "/api/v1/scrape", json={})
    return info.value


def _surfaces(err: Exception) -> list:
    out = [str(err), repr(err), repr(vars(err))]
    response = getattr(err, "response", None)
    if response is not None:
        out.append(repr(dict(response.request.headers)))
        out.append(repr(response.request.headers))
    try:
        out.append(repr(pickle.dumps(err)))
    except Exception:
        pass
    return out


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 401, 402, 404, 422, 429, 500, 503])
async def test_http_errors_do_not_expose_key(status):
    err = await _raised(lambda r: httpx.Response(status, json={"detail": "x"}))
    for surface in _surfaces(err):
        assert KEY not in surface


@pytest.mark.asyncio
async def test_network_error_does_not_expose_key():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    err = await _raised(handler)
    for surface in _surfaces(err):
        assert KEY not in surface


def test_changelogs_tell_users_to_rotate_logged_keys():
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    for rel in ("sdk/python/CHANGELOG.md", "docs/changelog/sdk-error-key-redaction.md"):
        text = (root / rel).read_text().lower()
        assert "rotate" in text and "api key" in text
