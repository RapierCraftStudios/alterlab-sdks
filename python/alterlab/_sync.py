"""Generate ``AlterLabSync`` methods that mirror the async client's signatures."""

import functools
import inspect
from typing import Any, Callable, Container, Iterator, Tuple, Type


def make_sync_method(name: str, async_fn: Callable[..., Any]) -> Callable[..., Any]:
    """Build a sync method running ``self._client.<name>`` on ``self._run``.

    The wrapper carries ``async_fn``'s signature, docstring and annotations so
    ``help()``, IDEs and agents see the real parameters.
    """

    @functools.wraps(async_fn)
    def method(self: Any, *args: Any, **kwargs: Any) -> Any:
        return self._run(getattr(self._client, name)(*args, **kwargs))

    # wraps() sets __wrapped__ to the coroutine function; drop it so
    # inspect.iscoroutinefunction() reports the sync wrapper truthfully.
    del method.__wrapped__
    method.__signature__ = inspect.signature(async_fn)  # type: ignore[attr-defined]
    method.__qualname__ = name
    return method


def public_coroutine_methods(
    cls: Type[Any],
) -> Iterator[Tuple[str, Callable[..., Any]]]:
    """Yield ``(name, function)`` for each public ``async def`` method of ``cls``."""
    for name in dir(cls):
        if name.startswith("_"):
            continue
        fn = getattr(cls, name)
        if inspect.iscoroutinefunction(fn):
            yield name, fn


def install_sync_methods(
    sync_cls: Type[Any], async_cls: Type[Any], skip: Container[str] = ()
) -> None:
    """Attach a generated sync twin of every public coroutine method of ``async_cls``.

    Names in ``skip`` (e.g. ``close``, which also closes the event loop) keep
    their handwritten implementation.
    """
    for name, fn in public_coroutine_methods(async_cls):
        if name in skip:
            continue
        method = make_sync_method(name, fn)
        method.__qualname__ = f"{sync_cls.__name__}.{name}"
        method.__module__ = sync_cls.__module__
        setattr(sync_cls, name, method)
