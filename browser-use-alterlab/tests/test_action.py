from types import SimpleNamespace

import httpx

import alterlab_browser_use as bu


def _fetch(via, status, text):
    seen = {}

    def fetch(url, **kwargs):
        seen.update(url=url, **kwargs)
        return SimpleNamespace(via=via, status_code=status, text=text)

    return fetch, seen


def test_fetch_reports_route_and_truncates():
    fetch, seen = _fetch("alterlab", 200, "x" * 50)
    out = bu.fetch_blocked_page(
        "https://t.test/p", api_key="k", max_chars=10, fetch=fetch
    )
    assert out == "[alterlab status=200] https://t.test/p\n" + "x" * 10
    assert seen["api_key"] == "k"


def test_direct_page_is_reported_as_direct():
    fetch, _ = _fetch("direct", 200, "ok")
    assert bu.fetch_blocked_page("https://t.test", fetch=fetch).startswith(
        "[direct status=200]"
    )


def test_register_adds_action_with_description():
    registered = {}

    class Registry:
        def action(self, description):
            def decorate(fn):
                registered[description] = fn
                return fn

            return decorate

    controller = SimpleNamespace(registry=Registry())
    fn = bu.register_alterlab_actions(controller)
    assert registered[bu.ACTION_DESCRIPTION] is fn


def test_default_fetch_names_browser_use_on_alterlab_calls(monkeypatch):
    sent = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append((req.url.host, req.headers.get("X-AlterLab-Source", "")))
        if req.url.host == "t.test":
            return httpx.Response(403, text="Access denied")
        return httpx.Response(200, json={"content": {"markdown": "ok"}})

    real = httpx.Client
    monkeypatch.setattr(
        bu.httpx,
        "Client",
        lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
    )
    out = bu.fetch_blocked_page(
        "https://t.test/p", api_key="k", base_url="https://api.test"
    )
    assert out.startswith("[alterlab status=200]")
    assert sent[0] == ("t.test", "")
    assert sent[1][1].startswith("browser-use/")
