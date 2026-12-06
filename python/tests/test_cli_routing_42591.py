"""#42591: ``alterlab routing-policy`` previews, confirms and reports created/updated."""

import sys

from alterlab import cli, cli_routing


def _run(tmp_path, *extra):
    return cli.main(["routing-policy", "--dir", str(tmp_path), *extra])


def _tty(monkeypatch, answer):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt="": answer)


def test_dry_run_writes_nothing(tmp_path, capsys):
    assert _run(tmp_path, "--dry-run") == 0
    out = capsys.readouterr().out
    assert str(tmp_path / "CLAUDE.md") in out and cli_routing.BEGIN in out
    assert list(tmp_path.iterdir()) == []


def test_print_alias_leaves_existing_file_and_no_dirs(tmp_path):
    (tmp_path / "AGENTS.md").write_text("mine\n")
    _run(tmp_path, "--print", "--agent", "codex")
    _run(tmp_path, "--print", "--agent", "cursor")
    assert (tmp_path / "AGENTS.md").read_text() == "mine\n"
    assert not (tmp_path / ".cursor").exists()


def test_tty_decline_does_not_write(tmp_path, monkeypatch):
    _tty(monkeypatch, "n")
    assert _run(tmp_path) == 1
    assert not (tmp_path / "CLAUDE.md").exists()


def test_tty_accept_writes(tmp_path, monkeypatch):
    _tty(monkeypatch, "y")
    assert _run(tmp_path) == 0
    assert (tmp_path / "CLAUDE.md").is_file()


def test_yes_skips_prompt_on_tty(tmp_path, monkeypatch):
    _tty(monkeypatch, "n")
    assert _run(tmp_path, "--yes") == 0
    assert (tmp_path / "CLAUDE.md").is_file()


def test_reports_created_then_updated(tmp_path, capsys):
    _run(tmp_path)
    assert f"created: {tmp_path / 'CLAUDE.md'}" in capsys.readouterr().err
    _run(tmp_path, "--domains", "a.com")
    assert "updated:" in capsys.readouterr().err
    _run(tmp_path, "--domains", "a.com")
    assert "unchanged:" in capsys.readouterr().err
