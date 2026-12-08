"""Helpers for ``AlterLab.scrape``: browser-rendering resolution and public signature."""

import inspect
from typing import Any, Callable, Optional


def actions_render_enabled(mode: str, advanced: Optional[Any]) -> bool:
    """True when browser actions may run: ``mode="js"`` or ``advanced.render_js`` truthy."""
    return mode == "js" or bool(advanced and advanced.render_js)


def public_signature(
    fn: Callable[..., Any], hidden: str = "_on_rate_limited"
) -> inspect.Signature:
    """``fn``'s signature without the internal ``hidden`` parameter."""
    sig = inspect.signature(fn)
    return sig.replace(parameters=[p for n, p in sig.parameters.items() if n != hidden])
