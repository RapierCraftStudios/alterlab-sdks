"""`alterlab init`: detect, approve (email-less) or trial, write, undo, smoke scrape (#45297)."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from alterlab import cli, cli_auth, cli_data, cli_init, cli_trial, mcp_stdio


def _trial(**extra):
    expires = datetime.now(timezone.utc) + timedelta(hours=24)
    return {"key": "sk_trial_K", "expires_at": expires.isoformat(), **extra}


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    (h / ".claude").mkdir(parents=True)
    (h / ".cursor").mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    for name in ("ALTERLAB_API_KEY", "ALTERLAB_NO_TRIAL", "CI"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("ALTERLAB_SKILLS_DIR", raising=False)
    monkeypatch.setattr(cli_auth, "_keyring", lambda: None)
    monkeypatch.setattr("shutil.which", lambda b: None)
    return h


def _mock_http(monkeypatch, handler):
    real = httpx.Client

    def factory(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    monkeypatch.setattr(cli_auth.httpx, "Client", factory)


def _approving_handler(seen):
    def handler(request):
        if request.method == "POST" and request.url.path == "/api/v1/agent/signup":
            seen.append(json.loads(request.content))
            return httpx.Response(
                201,
                json={
                    "signup_id": "s1",
                    "verification_url": "https://x/v",
                    "user_code": "ABCD",
                    "poll_interval": 1,
                    "expires_in": 60,
                },
            )
        return httpx.Response(
            200,
            json={
                "status": "approved",
                "api_key": "sk_live_SECRET",
                "poll_interval": 1,
            },
        )

    return handler


def _run(argv, monkeypatch, smoke=True):
    monkeypatch.setattr(cli_init, "smoke_scrape", lambda key, url: smoke)
    monkeypatch.setattr(cli_auth.time, "sleep", lambda s: None)
    return cli.main(argv)


def test_detects_agents_from_home(home):
    assert cli_init.detect_agents(home) == ["claude", "cursor"]


def test_detects_nothing_and_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("shutil.which", lambda b: None)
    assert cli.main(["init", "--yes"]) == 1
    assert "no coding agent" in capsys.readouterr().err


def test_init_email_less_approval_writes_config_without_key(home, monkeypatch, capsys):
    seen = []
    _mock_http(monkeypatch, _approving_handler(seen))
    assert _run(["init", "--yes", "--agent", "cursor"], monkeypatch) == 0
    # surface "cli" and the agent's name, no email
    assert seen == [{"agent_name": "cursor", "surface": "cli"}]
    cfg = json.loads((home / ".cursor" / "mcp.json").read_text())
    assert cfg["mcpServers"]["alterlab"]["args"][-1] == "mcp"
    out = capsys.readouterr()
    assert (
        "sk_live_SECRET"
        not in out.out + out.err + (home / ".cursor" / "mcp.json").read_text()
    )
    assert "alterlab scrape" in out.out
    assert cli_auth.load_key() == "sk_live_SECRET"


def test_init_writes_claude_skill_and_shows_each_file(home, monkeypatch, capsys):
    _mock_http(monkeypatch, _approving_handler([]))
    assert _run(["init", "--yes", "--agent", "claude"], monkeypatch) == 0
    err = capsys.readouterr().err
    skill = home / ".claude" / "skills" / "alterlab" / "SKILL.md"
    assert skill.read_text() == mcp_stdio.SKILL_MD
    assert str(skill) in err and str(home / ".claude.json") in err


def test_init_merges_existing_json_and_undo_restores(home, monkeypatch):
    path = home / ".cursor" / "mcp.json"
    original = json.dumps({"mcpServers": {"other": {"command": "x"}}})
    path.write_text(original)
    _mock_http(monkeypatch, _approving_handler([]))
    assert _run(["init", "--yes", "--agent", "cursor"], monkeypatch) == 0
    merged = json.loads(path.read_text())["mcpServers"]
    assert set(merged) == {"other", "alterlab"}
    assert cli.main(["init", "--undo"]) == 0
    assert path.read_text() == original


def test_undo_removes_created_files(home, monkeypatch):
    _mock_http(monkeypatch, _approving_handler([]))
    assert _run(["init", "--yes", "--agent", "claude"], monkeypatch) == 0
    assert cli.main(["init", "--undo"]) == 0
    assert not (home / ".claude" / "skills" / "alterlab" / "SKILL.md").exists()
    assert not (home / ".claude.json").exists()
    assert cli.main(["init", "--undo"]) == 1  # manifest consumed


def test_undo_skips_files_edited_since(home, monkeypatch):
    _mock_http(monkeypatch, _approving_handler([]))
    assert _run(["init", "--yes", "--agent", "cursor"], monkeypatch) == 0
    path = home / ".cursor" / "mcp.json"
    path.write_text("{}")
    assert cli.main(["init", "--undo"]) == 0
    assert path.read_text() == "{}"


def test_codex_toml_entry_is_appended_once(home, monkeypatch):
    (home / ".codex").mkdir()
    cfg = home / ".codex" / "config.toml"
    cfg.write_text('model = "x"\n')
    _mock_http(monkeypatch, _approving_handler([]))
    assert _run(["init", "--yes", "--agent", "codex"], monkeypatch) == 0
    text = cfg.read_text()
    assert text.startswith('model = "x"') and text.count("[mcp_servers.alterlab]") == 1
    assert cli_init.plan_changes(["codex"], home) == []  # idempotent


def test_denied_approval_falls_back_to_trial_key(home, monkeypatch, capsys):
    def handler(request):
        if request.url.path == "/api/v1/agent/trial":
            return httpx.Response(201, json=_trial(claim_url="https://x/claim"))
        if request.method == "POST":
            return httpx.Response(
                201,
                json={
                    "signup_id": "s",
                    "verification_url": "u",
                    "user_code": "A",
                    "expires_in": 5,
                },
            )
        return httpx.Response(200, json={"status": "denied"})

    _mock_http(monkeypatch, handler)
    assert _run(["init", "--yes", "--agent", "cursor"], monkeypatch) == 0
    # Kept as the trial, not as the account key the SDKs read.
    assert cli_auth.load_key() is None
    assert cli_trial.load()["key"] == "sk_trial_K"
    with cli_data.agent_client() as client:  # what `alterlab mcp` uses
        assert client._client.api_key == "sk_trial_K"
    assert "https://x/claim" in capsys.readouterr().err


def test_trial_flag_skips_browser_approval(home, monkeypatch):
    paths = []

    def handler(request):
        paths.append(request.url.path)
        return httpx.Response(201, json=_trial())

    _mock_http(monkeypatch, handler)
    assert _run(["init", "--yes", "--trial", "--agent", "cursor"], monkeypatch) == 0
    assert paths == ["/api/v1/agent/trial"]


def test_no_key_anywhere_fails_without_writing(home, monkeypatch):
    _mock_http(monkeypatch, lambda r: httpx.Response(500))
    monkeypatch.setattr(
        cli_auth, "_send_with_retry", lambda *a, **k: httpx.Response(500)
    )
    assert _run(["init", "--yes", "--agent", "cursor"], monkeypatch) == 1
    assert not (home / ".cursor" / "mcp.json").exists()


def test_failed_smoke_scrape_is_not_success(home, monkeypatch, capsys):
    _mock_http(monkeypatch, _approving_handler([]))
    assert _run(["init", "--yes", "--agent", "cursor"], monkeypatch, smoke=False) == 1
    assert "Works" not in capsys.readouterr().out


def test_existing_key_skips_signup(home, monkeypatch):
    monkeypatch.setenv("ALTERLAB_API_KEY", "sk_have")
    _mock_http(monkeypatch, lambda r: pytest.fail("no network expected"))
    assert _run(["init", "--yes", "--agent", "cursor"], monkeypatch) == 0


def test_init_reuses_the_trial_of_an_earlier_command(home, monkeypatch):
    cli_auth.write_private(cli_trial._path(), _trial())
    _mock_http(monkeypatch, lambda r: pytest.fail("no second trial"))
    assert _run(["init", "--yes", "--trial", "--agent", "cursor"], monkeypatch) == 0


def test_init_does_not_replace_an_ended_trial(home, monkeypatch, capsys):
    cli_auth.write_private(
        cli_trial._path(), {"key": "sk_old", "expires_at": "2020-01-01T00:00:00Z"}
    )
    _mock_http(monkeypatch, lambda r: pytest.fail("no second trial"))
    assert _run(["init", "--yes", "--trial", "--agent", "cursor"], monkeypatch) == 1
    assert "trial has ended" in capsys.readouterr().err
    assert not (home / ".cursor" / "mcp.json").exists()


def test_mcp_never_starts_a_trial(home, monkeypatch):
    _mock_http(monkeypatch, lambda r: pytest.fail("no network expected"))
    with pytest.raises(Exception, match="alterlab login"):
        cli_data.agent_client()
