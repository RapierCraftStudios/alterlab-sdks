"""``alterlab init``: set up a coding agent in one command and one browser approval (#45297).

Detects installed agents, gets a key (email-less device approval, or a keyless trial key),
writes the MCP entry and the skill for each agent after showing the change, runs one
scrape, and records what it touched so ``alterlab init --undo`` restores every file.
The API key is stored by ``cli_auth`` (keychain or 0600 file) and never written into an
agent's config: the MCP entry just runs ``alterlab mcp``, which reads the stored key.
"""

import difflib
import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from . import cli_auth, mcp_stdio

SERVER_NAME = "alterlab"
SMOKE_URL = "https://example.com"
NEXT_COMMAND = "alterlab scrape https://news.ycombinator.com"
MCP_ARGS = ["mcp"]


@dataclass(frozen=True)
class AgentSpec:
    name: str
    binary: str
    home_dir: str  # directory under $HOME whose presence means the agent is installed
    mcp_path: str  # path under $HOME
    mcp_format: str  # "json" or "toml"
    skill_agent: Optional[str] = None  # mcp_stdio.skill_dir agent, if it has skills


AGENTS: Dict[str, AgentSpec] = {
    spec.name: spec
    for spec in (
        AgentSpec("claude", "claude", ".claude", ".claude.json", "json", "claude"),
        AgentSpec("codex", "codex", ".codex", ".codex/config.toml", "toml", "codex"),
        AgentSpec("cursor", "cursor", ".cursor", ".cursor/mcp.json", "json"),
        AgentSpec(
            "windsurf",
            "windsurf",
            ".codeium/windsurf",
            ".codeium/windsurf/mcp_config.json",
            "json",
        ),
    )
}


def detect_agents(home: Optional[Path] = None) -> List[str]:
    """Agents found on this machine: on PATH or with their config directory present."""
    home = home or Path.home()
    return [
        name
        for name, spec in AGENTS.items()
        if shutil.which(spec.binary) or (home / spec.home_dir).is_dir()
    ]


def _manifest_path() -> Path:
    return cli_auth._config_path().parent / "init-manifest.json"


def _mcp_command() -> List[str]:
    if shutil.which("alterlab"):
        return ["alterlab"] + MCP_ARGS
    return ["uvx", "alterlab"] + MCP_ARGS


def _json_config(existing: str, command: List[str]) -> str:
    data: Dict[str, Any] = json.loads(existing) if existing.strip() else {}
    if not isinstance(data, dict):
        raise ValueError("MCP config is not a JSON object")
    servers = data.setdefault("mcpServers", {})
    servers[SERVER_NAME] = {"command": command[0], "args": command[1:]}
    return json.dumps(data, indent=2) + "\n"


def _toml_config(existing: str, command: List[str]) -> str:
    header = f"[mcp_servers.{SERVER_NAME}]"
    if header in existing:
        return existing  # already configured; leave the user's entry alone
    block = f"{header}\ncommand = {json.dumps(command[0])}\nargs = {json.dumps(command[1:])}\n"
    sep = (
        ""
        if not existing or existing.endswith("\n\n")
        else ("\n" if existing.endswith("\n") else "\n\n")
    )
    return existing + sep + block


def plan_changes(
    agents: List[str], home: Optional[Path] = None
) -> List[Dict[str, Any]]:
    """Files to write: ``{path, old (None if new), new}``. Pure: touches nothing."""
    home = home or Path.home()
    command = _mcp_command()
    changes: List[Dict[str, Any]] = []
    for name in agents:
        spec = AGENTS[name]
        targets = [(home / spec.mcp_path, None)]
        if spec.skill_agent:
            targets.append(
                (
                    mcp_stdio.skill_dir(spec.skill_agent) / "alterlab" / "SKILL.md",
                    mcp_stdio.SKILL_MD,
                )
            )
        for path, fixed in targets:
            old = path.read_text() if path.is_file() else None
            if fixed is not None:
                new = fixed
            elif spec.mcp_format == "json":
                new = _json_config(old or "", command)
            else:
                new = _toml_config(old or "", command)
            if new != old and not any(c["path"] == path for c in changes):
                changes.append({"path": path, "old": old, "new": new})
    return changes


def show_changes(changes: List[Dict[str, Any]], out=None) -> None:
    out = out or sys.stderr
    for change in changes:
        label = "create" if change["old"] is None else "update"
        print(f"\n{label}: {change['path']}", file=out)
        diff = difflib.unified_diff(
            (change["old"] or "").splitlines(),
            change["new"].splitlines(),
            "before",
            "after",
            lineterm="",
        )
        for line in diff:
            print(f"  {line}", file=out)


def apply_changes(changes: List[Dict[str, Any]]) -> None:
    """Write the files, recording originals first so ``undo`` can restore them."""
    manifest = [
        {"path": str(c["path"]), "old": c["old"], "new": c["new"]} for c in changes
    ]
    mpath = _manifest_path()
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(manifest))
    for change in changes:
        change["path"].parent.mkdir(parents=True, exist_ok=True)
        change["path"].write_text(change["new"])


def undo() -> int:
    """Restore every file the last init changed (skipping any edited since)."""
    mpath = _manifest_path()
    if not mpath.is_file():
        print("alterlab: nothing to undo", file=sys.stderr)
        return 1
    for entry in json.loads(mpath.read_text()):
        path = Path(entry["path"])
        if not path.is_file() or path.read_text() != entry["new"]:
            print(f"skipped (changed since init): {path}", file=sys.stderr)
            continue
        if entry["old"] is None:
            path.unlink()
            print(f"removed: {path}", file=sys.stderr)
        else:
            path.write_text(entry["old"])
            print(f"restored: {path}", file=sys.stderr)
    mpath.unlink()
    return 0


def trial_key(base_url: str, client: Optional[httpx.Client] = None) -> Optional[str]:
    """Keyless trial key (POST /agent/trial); stored like a login key."""
    own = client is None
    http = client or httpx.Client(
        base_url=base_url, timeout=30, headers={"User-Agent": "alterlab-cli"}
    )
    try:
        resp = http.post("/api/v1/agent/trial")
        if resp.status_code >= 400:
            return None
        data = resp.json()
        key = data.get("key")
        if not key:
            return None
        where = cli_auth.store_key(key)
        print(
            f"Trial key saved to {where} (capped, expires {data.get('expires_at', 'soon')}).",
            file=sys.stderr,
        )
        claim = data.get("claim_url")
        if claim:
            print(f"Keep it permanently: open {claim}", file=sys.stderr)
        return key
    except (httpx.HTTPError, ValueError):
        return None
    finally:
        if own:
            http.close()


def smoke_scrape(key: str, base_url: str) -> bool:
    from .client import AlterLabSync

    try:
        with AlterLabSync(api_key=key, base_url=base_url) as client:
            client.scrape(SMOKE_URL, formats=["markdown"])
        return True
    except Exception as exc:  # any failure means the setup is not proven
        print(f"alterlab: test scrape failed: {type(exc).__name__}", file=sys.stderr)
        return False


def run_init(args, sleep=None) -> int:
    if args.undo:
        return undo()
    home = Path.home()
    agents = [args.agent] if args.agent else detect_agents(home)
    if not agents:
        print(
            "alterlab: no coding agent found (looked for claude, codex, cursor, windsurf). "
            "Use --agent NAME to set one up anyway.",
            file=sys.stderr,
        )
        return 1
    print(f"Agents: {', '.join(agents)}", file=sys.stderr)
    changes = plan_changes(agents, home)
    show_changes(changes)

    key = cli_auth.load_key()
    if not key:
        key = _get_key(args, agents[0], sleep)
        if not key:
            return 1
    if changes:
        interactive = sys.stdin.isatty() and sys.stdout.isatty()
        if not args.yes and interactive:
            if input("\nWrite these files? [y/N] ").strip().lower() not in ("y", "yes"):
                print("alterlab: aborted, no files written", file=sys.stderr)
                return 1
        apply_changes(changes)
        print("Run `alterlab init --undo` to revert these files.", file=sys.stderr)
    else:
        print("Already configured; no files changed.", file=sys.stderr)

    if not smoke_scrape(key, args.base_url):
        return 1
    print(f"Works. Next, try: {NEXT_COMMAND}")
    return 0


def _get_key(args, agent: str, sleep) -> Optional[str]:
    """Browser approval first; a trial key when approval is skipped, denied or times out."""
    if not args.trial:
        kwargs = {"sleep": sleep} if sleep else {}
        rc = cli_auth.login(
            None, agent_name=agent, base_url=args.base_url, surface="cli", **kwargs
        )
        if rc == 0:
            return cli_auth.load_key()
        print("Approval did not complete; using a trial key.", file=sys.stderr)
    key = trial_key(args.base_url)
    if not key:
        print("alterlab: could not get a key", file=sys.stderr)
    return key
