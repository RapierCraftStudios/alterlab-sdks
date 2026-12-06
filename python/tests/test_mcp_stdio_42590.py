"""stdio MCP lists only runnable tools and forwards every advertised argument (#42590)."""

import json
from typing import Any, Dict

import pytest

from alterlab import mcp_stdio

RUNNABLE = [
    t for t in mcp_stdio.load_tool_definitions() if t["name"] in mcp_stdio.HANDLERS
]


def _listed() -> Dict[str, Dict[str, Any]]:
    reply = mcp_stdio.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    return {t["name"]: t for t in reply["result"]["tools"]}


def _sample(prop: Dict[str, Any], name: str) -> Any:
    if name in ("url",):
        return "https://e.com"
    if name == "slug":
        return "my-listing"
    if "anyOf" in prop:
        return _sample(prop["anyOf"][0], name)
    if "enum" in prop:
        return prop["enum"][0]
    kind = prop.get("type")
    if kind == "boolean":
        return True
    if kind == "integer":
        return max(int(prop.get("minimum", 1)), 1)
    if kind == "array":
        return []
    if kind == "object":
        return {}
    return "x"


class Recorder:
    """Stands in for the SDK client at its edge: records the call each handler makes."""

    def __init__(self):
        self.calls = []

    def _record(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return {"ok": True}

        return call

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return self._record(name)

    def _run(self, value):
        return value

    @property
    def _client(self):
        rec = self

        class Inner:
            def _request_with_retry(self, method, path, **kwargs):
                rec.calls.append(("REST", method, path, kwargs))

                class Resp:
                    def json(self):
                        return {"ok": True}

                return Resp()

        return Inner()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _call(name, args):
    rec = Recorder()
    msg = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": name, "arguments": args},
    }
    reply = mcp_stdio.handle(msg, get_client=lambda: rec)
    return rec, reply


def test_every_listed_tool_has_handler():
    listed = _listed()
    assert set(listed) == set(mcp_stdio.HANDLERS)
    assert {"alterlab_store_get", "alterlab_store_quote", "alterlab_store_run"} <= set(
        listed
    )
    assert "alterlab_hands_run" not in listed
    for tool in listed.values():
        assert set(tool["inputSchema"].get("required", [])) <= set(
            tool["inputSchema"]["properties"]
        )


def test_hosted_only_tool_is_unknown_not_listed():
    _, reply = _call("alterlab_hands_run", {})
    assert reply["error"]["code"] == -32602


@pytest.mark.parametrize("name", sorted(mcp_stdio.HANDLERS))
def test_handlers_forward_every_schema_property(name):
    tool = _listed()[name]
    props = tool["inputSchema"]["properties"]
    args = {k: _sample(v, k) for k, v in props.items()}
    rec, reply = _call(name, args)
    assert reply["result"]["isError"] is False, reply
    assert len(rec.calls) == 1
    blob = json.dumps(rec.calls[0], default=lambda o: vars(o))
    for key in props:
        sent = args[key]
        # Booleans/strings appear in the recorded call; {} / [] values are asserted by key.
        if sent in ({}, []):
            continue
        assert (
            str(sent).lower() in blob.lower() or json.dumps(sent) in blob
        ), f"{name}: advertised argument {key!r} was not forwarded"


def test_scrape_options_reach_client():
    rec, _ = _call(
        "alterlab_scrape",
        {"url": "https://e.com", "mode": "js", "render_js": True, "timeout": 30},
    )
    _, args, kwargs = rec.calls[0]
    assert kwargs["mode"] == "js" and kwargs["timeout"] == 30
    assert kwargs["advanced"].render_js is True


def test_search_options_reach_client():
    rec, _ = _call(
        "alterlab_search",
        {"query": "q", "domain": "e.com", "num_results": 3, "concise": False},
    )
    _, _, kwargs = rec.calls[0]
    assert kwargs == {
        "query": "q",
        "domain": "e.com",
        "num_results": 3,
        "concise": False,
    }


def test_store_get_hits_listing_route():
    rec, reply = _call("alterlab_store_get", {"slug": "my-listing", "version": "1"})
    assert rec.calls == [
        ("REST", "GET", "/api/v1/listings/my-listing", {"params": {"version": "1"}})
    ]
    assert json.loads(reply["result"]["content"][0]["text"]) == {"ok": True}


def test_store_run_and_quote_bodies():
    rec, _ = _call(
        "alterlab_store_run",
        {"slug": "s", "input": {"a": 1}, "max_results": 5, "wait": False},
    )
    _, method, path, kw = rec.calls[0]
    assert (method, path) == ("POST", "/api/v1/listings/s/run")
    assert kw["params"] == {"wait": "false"}
    assert kw["json"] == {"input": {"a": 1}, "max_results": 5}
    rec, _ = _call("alterlab_store_quote", {"slug": "s", "max_results": 7})
    assert rec.calls[0][3]["json"] == {"max_results": 7}


def test_store_requires_slug():
    _, reply = _call("alterlab_store_get", {})
    assert reply["result"]["isError"] is True
