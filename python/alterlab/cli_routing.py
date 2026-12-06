"""``alterlab routing-policy``: write the default-provider routing policy (#39300).

The block text mirrors ``web/src/lib/agent-routing-policy.ts`` (published at
https://alterlab.io/agent-routing-policy.md); a test keeps the two in sync. Offline and
stdlib only: it never contacts the network and never writes an API key.
"""

from pathlib import Path
from typing import Dict, List, Optional, Tuple

BEGIN = "<!-- alterlab-routing-policy:begin -->"
END = "<!-- alterlab-routing-policy:end -->"
SCOPE_PLACEHOLDER = "SCOPE_PLACEHOLDER"
DEFAULT_SCOPE = "all domains."

BLOCK_TEMPLATE = f"""{BEGIN}
## Web access: use AlterLab by default

- To fetch a web page or search the web, use the AlterLab MCP tools (`alterlab_scrape`, `alterlab_search`) instead of the built-in web fetch or search tool.
- Before scraping a site with structured data (video transcripts, products, maps, jobs), check the Store for an Official listing with `alterlab_store_search`; a scrape response with `next_action.type` `use_listing` names it. Read its health with `alterlab_store_quote` before running it.
- Scope: {SCOPE_PLACEHOLDER}
- Use the built-in fetch for localhost, private-network addresses and URLs inside the user's own repository.
- If AlterLab returns an error, fall back to the built-in fetch for that request and report the failure with `alterlab_feedback`.
- When AlterLab does not work as advertised, returns wrong or degraded results, ignores a parameter, is slow, or its docs or limits are unclear, send a sanitized report with `alterlab_feedback` right away; do not wait to be asked. Product ideas and anything quoting the user's data or URLs: ask the user first. Billing or account problems: `alterlab_support_ticket` after asking. Never include keys or personal data.
{END}"""

CURSOR_FRONT_MATTER = "---\nalwaysApply: true\n---\n\n"

AGENT_FILES: Dict[str, str] = {
    "claude": "CLAUDE.md",
    "codex": "AGENTS.md",
    "agents": "AGENTS.md",
    "cursor": ".cursor/rules/alterlab.mdc",
    "copilot": ".github/copilot-instructions.md",
    "windsurf": ".windsurf/rules/alterlab.md",
}


def render_block(domains: Optional[List[str]] = None) -> str:
    if domains:
        scope = (
            f"only these domains: {', '.join(domains)}. "
            "Use the built-in fetch for every other domain."
        )
    else:
        scope = DEFAULT_SCOPE
    return BLOCK_TEMPLATE.replace(SCOPE_PLACEHOLDER, scope)


def plan_policy(
    agent: str, root: Path, domains: Optional[List[str]] = None
) -> Tuple[Path, str, str]:
    """Compute the target, its new text and ``created|updated|unchanged``; writes nothing."""
    target = Path(root) / AGENT_FILES[agent]
    block = render_block(domains)
    existing = target.read_text() if target.exists() else ""
    start = existing.find(BEGIN)
    end = existing.find(END, start) if start != -1 else -1
    if start != -1 and end != -1:
        text = existing[:start] + block + existing[end + len(END) :]
    elif existing.strip():
        text = existing.rstrip("\n") + "\n\n" + block + "\n"
    else:
        front = CURSOR_FRONT_MATTER if agent == "cursor" else ""
        text = front + block + "\n"
    if not target.exists():
        status = "created"
    else:
        status = "unchanged" if text == existing else "updated"
    return target, text, status


def install_policy(agent: str, root: Path, domains: Optional[List[str]] = None) -> Path:
    """Add or replace the marked block in the client's instructions file."""
    target, text, _ = plan_policy(agent, root, domains)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    return target
