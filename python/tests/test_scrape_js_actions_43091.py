"""#43091: mode="js" enables actions, and the sync scrape exposes real parameters."""

import inspect
import json

import httpx
import pytest

from alterlab import AdvancedOptions, AlterLab, AlterLabSync, AlterLabValidationError

_OK = {"url": "https://example.com", "status_code": 200, "content": {"markdown": "ok"}}
ACTIONS = [{"type": "click", "selector": "#a"}]


def _client(bodies: list) -> AlterLab:
    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=_OK)

    client = AlterLab(api_key="sk_test_x", max_retries=1)
    client.client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )
    return client


@pytest.mark.asyncio
async def test_mode_js_actions_without_render_js():
    bodies: list = []
    await _client(bodies).scrape("https://example.com", mode="js", actions=ACTIONS)
    assert bodies[0]["advanced"]["render_js"] is True
    assert bodies[0]["advanced"]["actions"] == ACTIONS


@pytest.mark.asyncio
async def test_mode_js_does_not_mutate_caller_options():
    bodies: list = []
    adv = AdvancedOptions(markdown=True)
    await _client(bodies).scrape(
        "https://example.com", mode="js", advanced=adv, actions=ACTIONS
    )
    assert bodies[0]["advanced"]["render_js"] is True
    assert adv.render_js is False


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["auto", "html"])
async def test_actions_without_render_js_still_rejected(mode):
    with pytest.raises(AlterLabValidationError):
        await _client([]).scrape("https://example.com", mode=mode, actions=ACTIONS)


@pytest.mark.asyncio
async def test_render_js_auto_still_accepted():
    bodies: list = []
    await _client(bodies).scrape(
        "https://example.com",
        advanced=AdvancedOptions(render_js="auto"),
        actions=ACTIONS,
    )
    assert bodies[0]["advanced"]["render_js"] == "auto"


@pytest.mark.parametrize("cls", [AlterLab, AlterLabSync])
def test_sync_scrape_signature_is_real(cls):
    params = inspect.signature(cls.scrape).parameters
    kinds = {p.kind for p in params.values()}
    assert inspect.Parameter.VAR_POSITIONAL not in kinds
    assert inspect.Parameter.VAR_KEYWORD not in kinds
    assert {"url", "mode", "advanced", "actions"} <= set(params)
    assert "_on_rate_limited" not in params
