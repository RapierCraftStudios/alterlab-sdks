from types import SimpleNamespace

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
