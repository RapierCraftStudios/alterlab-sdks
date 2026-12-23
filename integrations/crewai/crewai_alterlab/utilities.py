"""Shared AlterLab API wrapper used by CrewAI tools.

Centralises client construction and response-to-content extraction so that
tool classes stay thin.
"""

import os
from typing import Any, Dict, Optional


def get_api_key(api_key: Optional[str] = None) -> str:
    """Resolve the AlterLab API key.

    Args:
        api_key: Explicit key. Falls back to the ``ALTERLAB_API_KEY``
            environment variable, then the key saved by ``alterlab login``.

    Returns:
        The resolved API key.

    Raises:
        ValueError: If no key can be resolved.
    """
    if api_key:
        return api_key
    from alterlab.cli_auth import load_key

    key = load_key()
    if not key:
        raise ValueError(
            "AlterLab API key is required. Pass api_key, set the ALTERLAB_API_KEY "
            "environment variable, or run `alterlab login`. Get a free key: "
            "https://alterlab.io/signup?utm_source=crewai&utm_medium=sdk"
            "&utm_campaign=missing-key"
        )
    return key


def tag_client(client: Any) -> Any:
    """Name this adapter in ``X-AlterLab-Source`` on an ``alterlab`` client."""
    from crewai_alterlab import __version__

    inner = getattr(client, "_client", client)  # AlterLabSync wraps AlterLab
    inner.client.headers["X-AlterLab-Source"] = f"crewai/{__version__}"
    return client


def get_api_url(api_url: Optional[str] = None) -> str:
    """Resolve the AlterLab API base URL.

    Args:
        api_url: Explicit URL. Falls back to ``ALTERLAB_API_URL`` env var
            or ``https://api.alterlab.io``.

    Returns:
        The resolved base URL.
    """
    return api_url or os.getenv("ALTERLAB_API_URL") or "https://api.alterlab.io"


def extract_page_content(result: Dict[str, Any]) -> str:
    """Extract page content from an AlterLab API response.

    Priority order: markdown > text > html > raw content string.

    Args:
        result: AlterLab API response dictionary.

    Returns:
        Extracted content string, or empty string if no content found.
    """
    content = result.get("content")

    # Multi-format response (dict with format keys)
    if isinstance(content, dict):
        if content.get("markdown"):
            return content["markdown"]
        if content.get("text"):
            return content["text"]
        if content.get("html"):
            return content["html"]
        return ""

    # Legacy single-format response (string)
    if isinstance(content, str):
        return content

    return ""
