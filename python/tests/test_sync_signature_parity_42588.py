"""AlterLabSync methods expose the async client's real signatures (#42588)."""

import inspect

import pytest

from alterlab import AlterLab, AlterLabSync
from alterlab._namespaces import SyncNamespace
from alterlab._sync import public_coroutine_methods

ASYNC_METHODS = [name for name, _ in public_coroutine_methods(AlterLab)]


def test_async_client_has_methods_to_compare():
    assert {"scrape", "crawl", "search", "get_job_status", "research"} <= set(
        ASYNC_METHODS
    )


# close is handwritten on AlterLabSync: it also closes the event loop.
PARITY_METHODS = [n for n in ASYNC_METHODS if n != "close"]


@pytest.mark.parametrize("name", PARITY_METHODS)
def test_sync_signature_matches_async(name):
    sync_fn = getattr(AlterLabSync, name)
    assert inspect.signature(sync_fn) == inspect.signature(getattr(AlterLab, name))
    assert not inspect.iscoroutinefunction(sync_fn)
    assert sync_fn.__doc__ == getattr(AlterLab, name).__doc__


@pytest.mark.parametrize("name", ASYNC_METHODS)
def test_every_async_method_has_sync_counterpart(name):
    assert callable(getattr(AlterLabSync, name, None))


def test_close_keeps_handwritten_loop_cleanup():
    client = AlterLabSync(api_key="sk_test_dummy")
    client.close()
    assert client._loop.is_closed()


def test_scrape_exposes_named_parameters():
    params = inspect.signature(AlterLabSync.scrape).parameters
    assert {"url", "mode", "advanced", "actions"} <= set(params)
    assert not {
        n for n, p in params.items() if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
    }


def test_sync_method_delegates_through_run():
    client = AlterLabSync(api_key="sk_test_dummy")
    try:
        seen = {}

        async def fake(artifact_id):
            seen["id"] = artifact_id
            return {"ok": True}

        client._client.get_artifact = fake
        assert client.get_artifact("a1") == {"ok": True}
        assert client.get_artifact(artifact_id="a2") == {"ok": True}
        assert seen["id"] == "a2"
    finally:
        client.close()


def test_sync_namespace_keeps_target_signature():
    class Target:
        async def ping(self, a: int, *, b: str = "x") -> str:
            return f"{a}{b}"

    ns = SyncNamespace(Target(), lambda coro: None)
    assert str(inspect.signature(ns.ping)) == "(a: int, *, b: str = 'x') -> str"
