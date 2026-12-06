"""#42586: default retry budget survives a 502/503 burst, HTML error bodies are
summarised, Retry-After is honoured and device-flow polling retries."""

import httpx
import pytest

import alterlab.client as client_module
from alterlab import AlterLab, cli_auth
from alterlab._transport import summarize_error_body

HTML_502 = (
    "<!DOCTYPE html><html><head><title>502 Bad Gateway</title>"
    "<style>body{color:red}</style></head><body><h1>Bad gateway</h1>"
    + "<p>cloudflare filler</p>" * 100
    + "</body></html>"
)


def _make_client(handler, **kwargs) -> AlterLab:
    client = AlterLab(api_key="sk_test_dummy", **kwargs)
    client.client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )
    return client


@pytest.fixture
def sleeps(monkeypatch):
    recorded = []

    async def fake_sleep(seconds):
        recorded.append(seconds)

    monkeypatch.setattr(client_module.asyncio, "sleep", fake_sleep)
    return recorded


@pytest.mark.asyncio
async def test_default_budget_survives_503_burst(sleeps):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) <= 5:
            return httpx.Response(503, text="unavailable")
        return httpx.Response(200, json={"credits": 1})

    client = _make_client(handler)
    resp = await client.get_usage()
    assert resp is not None
    assert sum(sleeps) >= 30
    assert sum(sleeps) <= client.max_retry_wait


@pytest.mark.asyncio
async def test_retry_after_on_503_is_honoured(sleeps):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(503, text="x", headers={"Retry-After": "20"})
        return httpx.Response(200, json={})

    await _make_client(handler).get_usage()
    assert sleeps and sleeps[0] >= 20


@pytest.mark.asyncio
async def test_html_body_summarised(sleeps):
    client = _make_client(lambda r: httpx.Response(502, text=HTML_502))
    with pytest.raises(Exception) as exc:
        await client.get_usage()
    msg = str(exc.value)
    assert "<" not in msg
    assert "HTTP 502 from edge" in msg
    assert len(msg) < 300


def test_summarize_negative_cases():
    assert summarize_error_body(504, "") == "HTTP 504 from edge"
    assert summarize_error_body(502, "plain text") == "plain text"
    assert len(summarize_error_body(502, "a" * 1000)) <= 200


def test_login_poll_retries_503(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("ALTERLAB_API_KEY", raising=False)
    monkeypatch.setattr(cli_auth, "_keyring", lambda: None)
    polls = []
    slept = []

    def handler(request):
        if request.method == "POST":
            return httpx.Response(
                201,
                json={
                    "signup_id": "s1",
                    "verification_url": "https://x/v",
                    "user_code": "ABCD",
                    "poll_interval": 1,
                    "expires_in": 600,
                },
            )
        polls.append(1)
        if len(polls) <= 2:
            return httpx.Response(503, text="<html>down</html>")
        return httpx.Response(
            200, json={"status": "approved", "api_key": "sk_live_X", "key_prefix": "sk"}
        )

    http = httpx.Client(
        base_url="https://api.alterlab.io", transport=httpx.MockTransport(handler)
    )
    rc = cli_auth.login("a@b.co", client=http, sleep=slept.append)
    assert rc == 0
    assert len(polls) == 3
