import inspect
import re
from unittest import mock

import httpx
import pytest
from scrapy.http import HtmlResponse, Request

import scrapy_alterlab.middleware as mw
from scrapy_alterlab.middleware import AlterLabFallbackMiddleware

CLOUDFLARE = (
    "<html><head><title>Just a moment...</title></head>"
    "<body>challenge-platform</body></html>"
)
DATADOME = "<html><body><script src='https://geo.captcha-delivery.com/c.js'></script>datadome</body></html>"
REAL = (
    "<html><body><h1>Products</h1>"
    + "<p>An ordinary page of text.</p>" * 10
    + "</body></html>"
)


def _response(status, body, url="https://target.test/p"):
    request = Request(url)
    return request, HtmlResponse(
        url, status=status, body=body.encode(), encoding="utf-8"
    )


def _alterlab_server(calls):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        if req.url.path == "/api/v1/scrape":
            return httpx.Response(200, json={"content": {"markdown": "# real page"}})
        return httpx.Response(404)

    return handler


@pytest.fixture
def api_calls():
    """Record AlterLab API calls; the deferred thread hop is replaced by a marker."""
    calls = []
    with mock.patch.object(
        mw.httpx, "HTTPTransport", lambda: httpx.MockTransport(_alterlab_server(calls))
    ), mock.patch.object(mw, "deferToThread", lambda f, *a: ("deferred", f, a)):
        yield calls


@pytest.mark.parametrize(
    "status,body", [(403, CLOUDFLARE), (200, DATADOME), (503, CLOUDFLARE)]
)
def test_challenge_response_is_routed_to_alterlab(api_calls, status, body):
    request, response = _response(status, body)
    middleware = AlterLabFallbackMiddleware(api_key="k", base_url="https://api.test")
    out = middleware.process_response(request, response, None)
    assert out[0] == "deferred"  # the fallback runs off the reactor thread
    result = middleware._fallback(request, response)
    assert result.body == b"# real page"
    assert request.meta["alterlab_via"] == "alterlab"
    assert api_calls == ["/api/v1/scrape"]  # origin was replayed, never re-requested


def test_normal_200_passes_through_untouched(api_calls):
    request, response = _response(200, REAL)
    out = AlterLabFallbackMiddleware(api_key="k").process_response(
        request, response, None
    )
    assert out is response
    assert api_calls == []


@pytest.mark.parametrize("status", [404, 500])
def test_plain_errors_are_not_routed(api_calls, status):
    request, response = _response(status, "<html><body>Not found</body></html>")
    out = AlterLabFallbackMiddleware(api_key="k").process_response(
        request, response, None
    )
    assert out is response
    assert api_calls == []


def test_opt_out_meta_skips_fallback(api_calls):
    request, response = _response(403, CLOUDFLARE)
    request.meta["dont_alterlab"] = True
    assert (
        AlterLabFallbackMiddleware(api_key="k").process_response(
            request, response, None
        )
        is response
    )


def test_failed_fallback_returns_original_response():
    request, response = _response(403, CLOUDFLARE)
    with mock.patch.object(mw, "fetch_with_fallback", side_effect=RuntimeError("down")):
        assert (
            AlterLabFallbackMiddleware(api_key="k")._fallback(request, response)
            is response
        )


def test_classification_has_no_domain_lists():
    code = "\n".join(
        line
        for line in inspect.getsource(mw).splitlines()
        if not line.lstrip().startswith(("#", '"'))
    )
    assert not re.search(r"[\"'][^\"' ]*\.(?:com|net|org|io)[\"']", code)
    for needle in ("urlparse", "urlsplit", ".host", "allowlist", "denylist"):
        assert needle not in code


def test_alterlab_calls_name_scrapy_but_trial_mint_does_not():
    scrape = httpx.Request(
        "POST",
        "https://api.test/api/v1/scrape",
        headers={"X-AlterLab-Source": "unblock-fetch/0"},
    )
    trial = httpx.Request(
        "POST",
        "https://api.test/api/v1/agent/trial",
        headers={"X-AlterLab-Source": "unblock-fetch/0"},
    )
    origin = httpx.Request("GET", "https://target.test/p")
    for request in (scrape, trial, origin):
        mw._tag_request(request)
    assert scrape.headers["X-AlterLab-Source"].startswith("scrapy/")
    assert trial.headers["X-AlterLab-Source"] == "unblock-fetch/0"
    assert "X-AlterLab-Source" not in origin.headers


def test_fallback_sends_scrapy_source():
    sources = []

    def handler(req: httpx.Request) -> httpx.Response:
        sources.append(req.headers.get("X-AlterLab-Source", ""))
        return httpx.Response(200, json={"content": {"markdown": "# real page"}})

    request, response = _response(403, CLOUDFLARE)
    with mock.patch.object(
        mw.httpx, "HTTPTransport", lambda: httpx.MockTransport(handler)
    ):
        AlterLabFallbackMiddleware(api_key="k", base_url="https://api.test")._fallback(
            request, response
        )
    assert [s.split("/")[0] for s in sources] == ["scrapy"]
