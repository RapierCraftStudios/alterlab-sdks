"""Network errors carry type, phase and request even when str(exc) is empty."""

import httpx
import pytest

from alterlab.client import _describe_network_error

CASES = [
    (httpx.PoolTimeout(""), "pool", "pool exhausted"),
    (httpx.ConnectTimeout(""), "connect", "could not reach api.alterlab.io"),
    (httpx.ConnectError(""), "connect", "could not reach api.alterlab.io"),
    (httpx.ReadTimeout(""), "read", "poll the job"),
    (httpx.RemoteProtocolError(""), "transport", "retry"),
]


@pytest.mark.parametrize("exc,phase,hint", CASES)
def test_network_error_message_is_never_empty(exc, phase, hint):
    err = _describe_network_error(exc, "POST", "/api/v1/scrape")
    msg = str(err)
    assert type(exc).__name__ in msg
    assert phase in msg and hint in msg
    assert "POST /api/v1/scrape" in msg
    assert "no detail from transport" in msg
    assert err.error_type == type(exc).__name__
    assert err.phase == phase
    assert err.retryable is True


@pytest.mark.asyncio
async def test_remote_protocol_error_is_wrapped_by_request_path():
    from alterlab import AlterLabError
    from alterlab.client import AlterLab

    def handler(request):
        raise httpx.RemoteProtocolError("")

    client = AlterLab(api_key="sk_test", max_retries=1)
    client.client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(AlterLabError) as info:
        await client._request_with_retry("GET", "/api/v1/x")
    assert "RemoteProtocolError" in str(info.value)


def test_read_timeout_on_job_path_includes_job_id():
    err = _describe_network_error(httpx.ReadTimeout(""), "GET", "/api/v1/jobs/abc-123")
    assert "job_id=abc-123" in str(err)
    assert err.job_id == "abc-123"
    assert (
        _describe_network_error(httpx.ReadTimeout(""), "POST", "/api/v1/scrape").job_id
        is None
    )


@pytest.mark.asyncio
async def test_concurrent_dropped_connections_never_empty():
    import asyncio

    from alterlab import AlterLabError
    from alterlab.client import AlterLab

    excs = [
        httpx.PoolTimeout,
        httpx.ReadTimeout,
        httpx.ConnectError,
        httpx.RemoteProtocolError,
    ]
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        raise excs[calls["n"] % len(excs)]("")

    client = AlterLab(api_key="sk_test", max_retries=1)
    client.client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )

    async def one():
        try:
            await client._request_with_retry("GET", "/api/v1/x")
        except AlterLabError as e:
            return e
        return None

    errs = await asyncio.gather(*[one() for _ in range(20)])
    assert all(e is not None for e in errs)
    for e in errs:
        msg = str(e)
        assert msg.strip() != "Network error:"
        assert e.error_type and e.error_type in msg
        assert e.retryable is True
