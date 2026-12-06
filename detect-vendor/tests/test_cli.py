"""CLI tests: offline modes, JSON shape and exit codes. No network is used."""

import json

import pytest

from detect_vendor import cli

BLOCKED = (
    "HTTP/1.1 403 Forbidden\r\nServer: cloudflare\r\nCF-RAY: 8a1-LHR\r\n\r\n"
    "<html><head><title>Just a moment...</title></head>"
    "<body><script>window._cf_chl_opt={}</script></body></html>"
)
CLEAN = "HTTP/1.1 200 OK\nContent-Type: text/html\n\n<html><body><p>hello</p></body></html>"


def _run(monkeypatch, capsys, argv, stdin=None):
    if stdin is not None:
        import io

        monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)
    return exc.value.code, capsys.readouterr()


def test_stdin_saved_response_detected(monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, ["--stdin", "--json"], BLOCKED)
    assert code == cli.EXIT_DETECTED
    data = json.loads(out.out)
    assert data["vendor"] == "cloudflare" and data["status"] == 403 and data["detected"]
    assert set(data) >= {"url", "status", "detected", "vendor", "challenge_type", "confidence"}


def test_stdin_clean_exit_zero(monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, ["--stdin"], CLEAN)
    assert code == cli.EXIT_CLEAN
    assert "No anti-bot vendor detected" in out.out


def test_headers_file(tmp_path, monkeypatch, capsys):
    hf = tmp_path / "h.txt"
    hf.write_text("HTTP/1.1 403\nx-datadome: protected\n")
    code, out = _run(monkeypatch, capsys, ["--headers-file", str(hf), "--json"])
    assert code == cli.EXIT_DETECTED
    assert json.loads(out.out)["vendor"] == "datadome"


def test_headers_file_json_with_body_file(tmp_path, monkeypatch, capsys):
    hf = tmp_path / "h.json"
    hf.write_text(json.dumps({"status": 403, "headers": {"server": "cloudflare"}}))
    bf = tmp_path / "b.html"
    bf.write_text("<title>Just a moment...</title><script>window._cf_chl_opt={}</script>")
    code, _ = _run(monkeypatch, capsys, ["--headers-file", str(hf), "--body-file", str(bf)])
    assert code == cli.EXIT_DETECTED


def test_json_saved_response_on_stdin(monkeypatch, capsys):
    payload = json.dumps({"status": 403, "headers": {"x-datadome": "1"}, "body": ""})
    code, _ = _run(monkeypatch, capsys, ["--stdin"], payload)
    assert code == cli.EXIT_DETECTED


def test_missing_headers_file_exits_2(monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, ["--headers-file", "/nonexistent/x"])
    assert code == cli.EXIT_ERROR
    assert "Error" in out.err


def test_url_mode_uses_detect_wrapper(monkeypatch, capsys):
    from detect_vendor.types import no_challenge

    monkeypatch.setattr(cli, "detect", lambda url, timeout=30.0: no_challenge())
    code, _ = _run(monkeypatch, capsys, ["example.com"])
    assert code == cli.EXIT_CLEAN


def test_parse_saved_response_without_status_line():
    assert cli.parse_saved_response("<html>x</html>") == (200, {}, "<html>x</html>")
