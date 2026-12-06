import asyncio
from unittest import mock

import httpx
import pytest

import alterlab_playwright_fallback as pf

CLOUDFLARE = "<html><head><title>Just a moment...</title></head><body>challenge-platform</body></html>"
DATADOME = "<html><body><script src='https://geo.captcha-delivery.com/c.js'></script></body></html>"
REAL = (
    "<html><body><h1>Products</h1>"
    + "<p>An ordinary page of text.</p>" * 10
    + "</body></html>"
)


class FakeResponse:
    def __init__(self, status, body, url="https://target.test/p"):
        self.status, self.url, self._body = status, url, body

    def text(self):
        return self._body


class AsyncFakeResponse(FakeResponse):
    async def text(self):
        return self._body


@pytest.fixture
def api_calls():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        if req.url.path == "/api/v1/scrape":
            return httpx.Response(200, json={"content": {"markdown": "# real page"}})
        return httpx.Response(404)

    with mock.patch.object(
        pf.httpx, "HTTPTransport", lambda: httpx.MockTransport(handler)
    ):
        yield calls


@pytest.mark.parametrize("status,body", [(403, CLOUDFLARE), (200, DATADOME)])
def test_challenge_page_is_fetched_via_alterlab(api_calls, status, body):
    result = pf.with_fallback(
        FakeResponse(status, body), api_key="k", base_url="https://api.test"
    )
    assert (result.via, result.text) == ("alterlab", "# real page")
    assert api_calls == ["/api/v1/scrape"]


def test_normal_page_stays_in_browser(api_calls):
    result = pf.with_fallback(FakeResponse(200, REAL), api_key="k")
    assert (result.via, result.text) == ("browser", REAL)
    assert api_calls == []


def test_plain_404_is_not_a_block(api_calls):
    result = pf.with_fallback(FakeResponse(404, "<html><body>Not found</body></html>"))
    assert result.via == "browser" and api_calls == []


def test_null_response_is_passed_through(api_calls):
    assert pf.with_fallback(None).via == "browser"


def test_async_variant(api_calls):
    async def goto():
        return AsyncFakeResponse(403, CLOUDFLARE)

    result = asyncio.run(
        pf.async_with_fallback(goto(), api_key="k", base_url="https://api.test")
    )
    assert result.via == "alterlab"
