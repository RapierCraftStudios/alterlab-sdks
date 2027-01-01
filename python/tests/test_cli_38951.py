"""#38951: the alterlab CLI (login, data commands, local tools, stdio MCP)."""

import base64
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

import alterlab
from alterlab import cli, cli_auth, cli_data, cli_local, cli_trial, mcp_stdio


def _http(handler):
    return httpx.Client(
        base_url="https://api.alterlab.io", transport=httpx.MockTransport(handler)
    )


def test_login_stores_key_and_never_prints_it(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("ALTERLAB_API_KEY", raising=False)
    monkeypatch.setattr(cli_auth, "_keyring", lambda: None)
    polls = []

    def handler(request):
        if request.method == "POST":
            assert request.url.path == "/api/v1/agent/signup"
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
        polls.append(1)
        if len(polls) == 1:
            return httpx.Response(200, json={"status": "pending", "poll_interval": 1})
        return httpx.Response(
            200,
            json={
                "status": "approved",
                "api_key": "sk_live_SECRET",
                "key_prefix": "sk_live_SE",
                "poll_interval": 1,
            },
        )

    rc = cli_auth.login("a@b.co", client=_http(handler), sleep=lambda s: None)
    out = capsys.readouterr()
    assert rc == 0
    assert "sk_live_SECRET" not in out.out + out.err
    assert "ABCD" in out.err
    assert cli_auth.load_key() == "sk_live_SECRET"
    assert (
        oct((tmp_path / "alterlab" / "credentials.json").stat().st_mode & 0o777)
        == "0o600"
    )


def _login_printed_before_first_poll(tmp_path, monkeypatch, capsys, start):
    """Run login; return (stderr at the first sleep, events in order) (#40849)."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(cli_auth, "_keyring", lambda: None)
    events, seen = [], {}

    def handler(request):
        if request.method == "POST":
            events.append("start")
            return httpx.Response(201, json=start)
        events.append("poll")
        return httpx.Response(200, json={"status": "denied", "poll_interval": 1})

    def sleep(_seconds):
        if "err" not in seen:
            seen["err"] = capsys.readouterr().err
        events.append("sleep")

    assert cli_auth.login("a@b.co", client=_http(handler), sleep=sleep) == 1
    return seen["err"], events


_START = {
    "signup_id": "s1",
    "verification_url": "https://x/agent/approve?code=ABCD",
    "verification_uri_complete": "https://x/agent/approve?code=ABCD",
    "user_code": "ABCD",
    "poll_interval": 1,
    "expires_in": 60,
}


def test_login_prints_user_message_and_gate_before_first_poll(
    tmp_path, monkeypatch, capsys
):
    start = {**_START, "user_message": "SERVER MESSAGE\n\n**Approval code: ABCD**"}
    err, events = _login_printed_before_first_poll(tmp_path, monkeypatch, capsys, start)
    assert events[:3] == ["start", "sleep", "poll"]
    assert "SERVER MESSAGE" in err and "**Approval code: ABCD**" in err
    assert cli_auth.DEVICE_FLOW_GATE in err
    assert err.index("SERVER MESSAGE") < err.index(cli_auth.DEVICE_FLOW_GATE)


def test_login_falls_back_to_local_user_message(tmp_path, monkeypatch, capsys):
    err, _ = _login_printed_before_first_poll(
        tmp_path, monkeypatch, capsys, dict(_START)
    )
    lines = err.split("\n")
    assert "https://x/agent/approve?code=ABCD" in lines
    assert "**Approval code: ABCD**" in lines
    assert "Only approve if you just started me" in err
    assert cli_auth.DEVICE_FLOW_GATE in err


def test_login_already_delivered_key_fails_cleanly(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    def handler(request):
        if request.method == "POST":
            return httpx.Response(
                201,
                json={
                    "signup_id": "s1",
                    "verification_url": "u",
                    "user_code": "C",
                    "poll_interval": 1,
                    "expires_in": 60,
                },
            )
        return httpx.Response(
            200, json={"status": "approved", "key_delivered": True, "poll_interval": 1}
        )

    assert cli_auth.login("a@b.co", client=_http(handler), sleep=lambda s: None) == 1
    assert "already delivered" in capsys.readouterr().err


class FakeClient:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def estimate_cost(self, url, **kw):
        self.calls.append(("estimate", url))
        return {"estimated_cost_usd": 0.01, "estimated_cost_microcents": 10000}

    def scrape(self, url, **kw):
        self.calls.append(("scrape", url))
        return {"content": "# hi", "billing": {"final_cost_microcents": 5000}}

    def map(self, url, **kw):
        return {
            "urls": ["https://e.com/a", "https://e.com/b"],
            "estimated_cost_usd": 0.0,
        }

    def search(self, q, **kw):
        return {"results": [{"title": "t"}], "credits_used": 1}

    def crawl_and_wait(self, url, **kw):
        return {"pages": [{"url": url}, {"url": url + "/2"}]}


@pytest.fixture
def fake(monkeypatch):
    c = FakeClient()
    monkeypatch.setenv("ALTERLAB_API_KEY", "sk_test_fake")
    monkeypatch.setattr(cli_data, "client_from_env", lambda: c)
    return c


def test_scrape_markdown_with_cost_on_stderr(fake, capsys):
    assert cli.main(["scrape", "https://e.com"]) == 0
    out = capsys.readouterr()
    assert out.out.strip() == "# hi"
    assert "cost $0.0050" in out.err


def test_map_streams_ndjson(fake, capsys):
    assert cli.main(["map", "https://e.com"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert [json.loads(x)["url"] for x in lines] == [
        "https://e.com/a",
        "https://e.com/b",
    ]


def test_crawl_and_search_stream_ndjson(fake, capsys):
    assert cli.main(["crawl", "https://e.com", "--max", "2"]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 2
    assert cli.main(["search", "q", "--content"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "t"


def test_estimate_prints_quote_and_does_not_scrape(fake, capsys):
    assert cli.main(["scrape", "https://e.com", "--estimate"]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out)["estimated_cost_usd"] == 0.01
    assert "estimated $0.0100" in out.err
    assert ("scrape", "https://e.com") not in fake.calls


def test_max_cost_blocks_expensive_scrape(fake, capsys):
    assert cli.main(["scrape", "https://e.com", "--max-cost", "0.001"]) == 1
    assert "exceeds --max-cost" in capsys.readouterr().err
    assert not any(c[0] == "scrape" for c in fake.calls)
    assert cli.main(["scrape", "https://e.com", "--max-cost", "0.5"]) == 0


def test_max_cost_fails_closed_without_estimator(fake, capsys):
    assert cli.main(["search", "q", "--max-cost", "1"]) == 1
    assert "cannot enforce" in capsys.readouterr().err


def test_batch_reads_stdin(fake, monkeypatch, capsys):
    fake.batch_scrape = lambda reqs: {"jobs": [{"url": r["url"]} for r in reqs]}
    monkeypatch.setattr("sys.stdin", io.StringIO("https://a.co\nhttps://b.co\n"))
    assert cli.main(["batch"]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 2


def test_fetch_skips_alterlab_when_direct_works(monkeypatch, capsys):
    monkeypatch.setattr(
        cli_data.httpx,
        "get",
        lambda *a, **k: httpx.Response(200, text="<h1>Hi</h1>" + "x" * 10),
    )
    monkeypatch.setattr(
        cli_data, "client_from_env", lambda: pytest.fail("must not call AlterLab")
    )
    assert cli.main(["fetch", "https://e.com"]) == 0
    assert "# Hi" in capsys.readouterr().out


def test_fetch_falls_back_when_blocked(fake, monkeypatch, capsys):
    monkeypatch.setattr(
        cli_data.httpx, "get", lambda *a, **k: httpx.Response(403, text="no")
    )
    assert cli.main(["fetch", "https://e.com"]) == 0
    assert ("scrape", "https://e.com") in fake.calls


@pytest.fixture
def no_alterlab_network(monkeypatch):
    """Local tools may hit the target only; any AlterLab host or client use fails."""
    seen = []
    real = httpx.Client.send

    def send(self, request, **kw):
        seen.append(str(request.url))
        assert "alterlab" not in request.url.host
        return httpx.Response(
            200,
            headers={"server": "cloudflare", "cf-ray": "1"},
            text="User-agent: GPTBot\nDisallow: /\nSitemap: https://e.com/s.xml\n",
            request=request,
        )

    monkeypatch.setattr(httpx.Client, "send", send)
    monkeypatch.setattr(
        cli_data,
        "client_from_env",
        lambda: pytest.fail("local tool used an AlterLab client"),
    )
    monkeypatch.setattr(cli_local, "_tls_info", lambda url: {})
    return seen


def test_local_tools_make_no_alterlab_calls(no_alterlab_network, tmp_path, capsys):
    page = tmp_path / "p.html"
    page.write_text("<h1>T</h1><p>a <a href='/x'>l</a></p>")
    for argv in (
        ["detect", "https://e.com"],
        ["doctor", "https://e.com"],
        ["robots", "https://e.com"],
        ["md", str(page)],
    ):
        assert cli.main(argv) == 0
    assert no_alterlab_network and all("e.com" in u for u in no_alterlab_network)
    out = capsys.readouterr().out
    assert "# T" in out and "[l](/x)" in out


def test_detect_and_robots_results(no_alterlab_network, capsys):
    cli.main(["detect", "https://e.com"])
    assert "cloudflare" in capsys.readouterr().out
    result = cli_local.robots("https://e.com/path")
    assert result["ai_crawlers"]["GPTBot"] == "blocked"
    assert result["ai_crawlers"]["CCBot"] == "allowed"
    assert result["sitemaps"] == ["https://e.com/s.xml"]


def test_mcp_lists_only_runnable_bundled_tools():
    tools = mcp_stdio.load_tool_definitions()
    reply = mcp_stdio.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    listed = [t["name"] for t in reply["result"]["tools"]]
    assert listed == [t["name"] for t in tools if t["name"] in mcp_stdio.HANDLERS]
    assert len(listed) >= 5 and len(listed) < len(tools)
    shared = (
        Path(__file__).resolve().parents[3] / "shared/mcp_tools/tool_definitions.json"
    )
    if shared.exists():
        assert json.loads(shared.read_text())["tools"] == tools


def test_mcp_call_and_serve_roundtrip():
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "alterlab_scrape",
                "arguments": {"url": "https://e.com"},
            },
        },
    ]
    out = io.StringIO()
    mcp_stdio.serve(io.StringIO("\n".join(json.dumps(m) for m in msgs)), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert (
        len(replies) == 2 and replies[0]["result"]["serverInfo"]["name"] == "alterlab"
    )
    assert (
        replies[1]["result"]["isError"] is True
    )  # not logged in, surfaced as tool error


def test_skill_install(tmp_path, monkeypatch):
    monkeypatch.setenv("ALTERLAB_SKILLS_DIR", str(tmp_path))
    assert cli.main(["skill", "install"]) == 0
    assert "alterlab scrape" in (tmp_path / "alterlab" / "SKILL.md").read_text()


def test_unauthenticated_data_command_errors_cleanly(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("ALTERLAB_API_KEY", raising=False)
    monkeypatch.setattr(cli_auth, "_keyring", lambda: None)
    assert cli.main(["map", "https://e.com"]) == 1
    assert "alterlab login" in capsys.readouterr().err


# --- keyless first run (free trial) and login without --email ----------------

_CLAIM = "https://alterlab.io/claim?t=signed"


def _trial_body(key="sk_trial_SECRET", hours=24):
    expires = datetime.now(timezone.utc) + timedelta(hours=hours)
    return {
        "key": key,
        "expires_at": expires.isoformat().replace("+00:00", "Z"),
        "request_cap": 50,
        "claim_url": _CLAIM,
    }


@pytest.fixture
def keyless(tmp_path, monkeypatch):
    """No key anywhere; the API is a mock. Returns the requests it saw and its knobs."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for name in ("ALTERLAB_API_KEY", "ALTERLAB_NO_TRIAL", "CI", "ALTERLAB_EMAIL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cli_auth, "_keyring", lambda: None)
    state = SimpleNamespace(
        requests=[],
        mint=(201, None),
        scrape=(200, {"content": "# hi"}),
        exchange=(404, {"detail": "Not Found"}),
        dir=tmp_path,
    )

    def handler(request):
        state.requests.append(request)
        path = request.url.path
        if path == "/api/v1/agent/trial":
            code, body = state.mint
            return httpx.Response(code, json=body or _trial_body())
        if path == cli_trial.EXCHANGE_PATH:
            code, body = state.exchange
            return httpx.Response(code, json=body)
        if path in ("/api/v1/scrape", "/api/v1/search"):
            reply = state.scrape
            if callable(reply):
                reply = reply(request.headers["x-api-key"])
            code, body = reply
            return httpx.Response(code, json=body)
        return httpx.Response(404, json={"detail": path})

    real_client, real_async = httpx.Client, httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        httpx, "Client", lambda **k: real_client(**{"transport": transport, **k})
    )
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **k: real_async(**{"transport": transport, **k}),
    )
    return state


def _paths(state):
    return [r.url.path for r in state.requests]


def test_keyless_scrape_mints_once_and_reuses_the_trial(keyless, capsys):
    assert cli.main(["scrape", "https://e.com"]) == 0
    out = capsys.readouterr()
    assert out.out == "# hi\n"
    notice = [ln for ln in out.err.splitlines() if "free trial" in ln]
    assert len(notice) == 1 and "50 calls" in notice[0] and _CLAIM in notice[0]
    assert "sk_trial_SECRET" not in out.out + out.err

    assert cli.main(["scrape", "https://e.com"]) == 0
    assert _paths(keyless).count("/api/v1/agent/trial") == 1
    assert keyless.requests[-1].headers["x-api-key"] == "sk_trial_SECRET"
    for request in keyless.requests:
        assert request.headers["x-alterlab-source"] == f"cli/{alterlab.__version__}"
        assert "sk_trial" not in str(request.url)
    stored = keyless.dir / "alterlab" / "trial.json"
    assert oct(stored.stat().st_mode & 0o777) == "0o600"
    # The SDKs never pick the trial up.
    assert cli_auth.load_key() is None


def test_expired_trial_is_never_replaced(keyless, capsys):
    cli_auth.write_private(cli_trial._path(), _trial_body("sk_trial_OLD", hours=-1))
    for _ in range(2):
        assert cli.main(["scrape", "https://e.com"]) == 1
        err = capsys.readouterr().err
        assert "trial has ended" in err and "alterlab login" in err and _CLAIM in err
    assert keyless.requests == []


def test_damaged_trial_file_does_not_mint_again(keyless):
    path = cli_trial._path()
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    assert cli.main(["scrape", "https://e.com"]) == 1
    assert keyless.requests == []


def _handback_trial(state, **extra):
    state.mint = (201, {**_trial_body(), "claim_exchange_url": "/x", **extra})


def _exchanges(state):
    return [r for r in state.requests if r.url.path == cli_trial.EXCHANGE_PATH]


def test_mint_sends_the_challenge_and_keeps_the_verifier_private(keyless, capsys):
    _handback_trial(keyless)
    assert cli.main(["scrape", "https://e.com"]) == 0
    record = cli_trial.load()
    verifier = record["code_verifier"]
    digest = hashlib.sha256(verifier.encode()).digest()
    assert json.loads(keyless.requests[0].content) == {
        "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("=")
    }
    assert oct(cli_trial._path().stat().st_mode & 0o777) == "0o600"
    out = capsys.readouterr()
    assert verifier not in out.out + out.err
    assert "Claim and connect my agent" in out.err
    for request in keyless.requests:
        assert verifier not in str(request.url) + request.content.decode()
    assert _exchanges(keyless) == []  # a working trial is not polled


def test_server_without_handback_is_never_asked(keyless):
    assert cli.main(["scrape", "https://e.com"]) == 0
    assert "code_verifier" not in cli_trial.load()
    keyless.scrape = (401, {"detail": "Invalid API key"})
    assert cli.main(["scrape", "https://e.com"]) == 1
    assert cli.main(["search", "q"]) == 1
    assert _exchanges(keyless) == []


def test_claimed_trial_collects_the_key_and_finishes_the_command(keyless, capsys):
    _handback_trial(keyless)
    assert cli.main(["scrape", "https://e.com"]) == 0
    capsys.readouterr()
    keyless.scrape = lambda key: (
        (200, {"content": "# mine"})
        if key == "sk_live_CLAIMED"
        else (401, {"detail": "Invalid API key"})
    )
    keyless.exchange = (200, {"status": "claimed", "key": "sk_live_CLAIMED"})
    assert cli.main(["scrape", "https://e.com"]) == 0
    out = capsys.readouterr()
    assert out.out == "# mine\n"
    assert "sk_live_CLAIMED" not in out.err and "free trial" not in out.err
    [sent] = _exchanges(keyless)
    body = json.loads(sent.content)
    assert body["token"] == "signed" and len(body["code_verifier"]) >= 43
    assert cli_auth.load_key() == "sk_live_CLAIMED"
    assert cli_trial.load() is None


@pytest.mark.parametrize("argv", [["scrape", "https://e.com"], ["search", "q"]])
def test_expired_or_out_of_trial_command_collects_first(keyless, argv):
    cli_auth.write_private(
        cli_trial._path(), {**_trial_body(hours=-1), "code_verifier": "v" * 64}
    )
    keyless.exchange = (200, {"status": "claimed", "key": "sk_live_CLAIMED"})
    cli.main(argv)
    assert [r.url.path for r in keyless.requests][0] == cli_trial.EXCHANGE_PATH
    assert keyless.requests[-1].headers["x-api-key"] == "sk_live_CLAIMED"
    assert cli_auth.load_key() == "sk_live_CLAIMED"


@pytest.mark.parametrize("status", [202, 403, 404, 410, 503])
def test_exchange_without_a_key_says_what_to_do(keyless, capsys, status):
    _handback_trial(keyless)
    assert cli.main(["scrape", "https://e.com"]) == 0
    capsys.readouterr()
    keyless.scrape = (401, {"detail": "Invalid API key"})
    keyless.exchange = (status, {"status": "pending"})
    assert cli.main(["scrape", "https://e.com"]) == 1
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and "alterlab login" in err[0]
    assert len(_exchanges(keyless)) == 1
    assert cli_auth.load_key() is None
    # A refusal is final; anything else is asked again by the next command only.
    cli.main(["scrape", "https://e.com"])
    assert len(_exchanges(keyless)) == (1 if status in (403, 410) else 2)
    assert _paths(keyless).count("/api/v1/agent/trial") == 1


@pytest.mark.parametrize(
    "name,value",
    [("ALTERLAB_NO_TRIAL", "1"), ("CI", "true"), ("ALTERLAB_API_KEY", " ")],
)
def test_no_trial_is_minted_when_refused(keyless, monkeypatch, capsys, name, value):
    monkeypatch.setenv(name, value)
    assert cli.main(["scrape", "https://e.com"]) == 1
    assert "alterlab login" in capsys.readouterr().err
    assert keyless.requests == []


def test_invalid_explicit_key_never_falls_back_to_a_trial(keyless, monkeypatch):
    monkeypatch.setenv("ALTERLAB_API_KEY", "sk_live_bad")
    keyless.scrape = (401, {"detail": "Invalid API key"})
    assert cli.main(["scrape", "https://e.com"]) == 1
    assert _paths(keyless) == ["/api/v1/scrape"]


def test_commands_outside_the_trial_ask_for_login(keyless, capsys):
    assert cli.main(["search", "q"]) == 1
    assert "alterlab login" in capsys.readouterr().err
    assert keyless.requests == []


def test_issuance_limit_prints_the_login_step(keyless, capsys):
    keyless.mint = (429, {"detail": "Trial token issuance limit reached"})
    assert cli.main(["scrape", "https://e.com"]) == 1
    out = capsys.readouterr()
    assert out.out == "" and "alterlab login" in out.err
    assert "Traceback" not in out.err and len(out.err.strip().splitlines()) == 1
    assert _paths(keyless) == ["/api/v1/agent/trial"]


def test_replaced_key_is_not_told_to_claim_again(keyless, capsys):
    """Claimed with the hand-back off: the CLI only sees its unexpired key refused."""
    keyless.scrape = (401, {"detail": "Invalid API key"})
    assert cli.main(["scrape", "https://e.com"]) == 1
    err = capsys.readouterr().err
    assert "replaced by a claim" in err and "claim this trial" not in err
    assert "alterlab login" in err and "ALTERLAB_API_KEY" in err


@pytest.mark.parametrize("status", [402, 403])
def test_trial_refusals_print_claim_and_login(keyless, capsys, status):
    keyless.scrape = (status, {"detail": "no"})
    assert cli.main(["scrape", "https://e.com"]) == 1
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and "alterlab login" in err[0] and _CLAIM in err[0]
    # A spent or claimed trial is kept until expiry, so no second one is minted.
    assert cli.main(["scrape", "https://e.com"]) == 1
    assert _paths(keyless).count("/api/v1/agent/trial") == 1


def test_login_without_email_saves_key_and_drops_the_trial(
    keyless, monkeypatch, capsys
):
    cli_auth.write_private(cli_trial._path(), _trial_body())
    opened, sent = [], []
    monkeypatch.setattr(cli_auth, "_open_browser", opened.append)

    def handler(request):
        sent.append(request)
        if request.url.path == "/api/v1/agent/signup":
            return httpx.Response(201, json=_START)
        if request.url.path.endswith("/ack"):
            return httpx.Response(200, json={"acknowledged": True})
        return httpx.Response(
            200,
            json={"status": "approved", "api_key": "sk_live_NEW", "delivery_id": "d1"},
        )

    assert cli_auth.login(None, client=_http(handler), sleep=lambda s: None) == 0
    assert json.loads(sent[0].content) == {"agent_name": "alterlab-cli"}
    assert [r.url.path for r in sent][-1] == "/api/v1/agent/signup/s1/ack"
    assert all(r.headers["x-alterlab-source"].startswith("cli/") for r in sent)
    assert opened == [_START["verification_uri_complete"]]
    assert cli_auth.load_key() == "sk_live_NEW"
    assert cli_trial.load() is None
    assert "sk_live_NEW" not in capsys.readouterr().err


def test_login_command_needs_no_email(monkeypatch):
    seen = []
    monkeypatch.delenv("ALTERLAB_EMAIL", raising=False)
    monkeypatch.setattr(cli_auth, "login", lambda *a: seen.append(a) or 0)
    assert cli.main(["login"]) == 0
    assert seen[0][0] is None


@pytest.mark.parametrize(
    "tty,display,opens", [(True, ":0", True), (False, ":0", False), (True, "", False)]
)
def test_browser_opens_only_for_a_person_with_a_display(
    monkeypatch, tty, display, opens
):
    opened = []
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("DISPLAY", display)
    monkeypatch.setattr(cli_auth.sys, "platform", "linux")
    stream = SimpleNamespace(isatty=lambda: tty)
    monkeypatch.setattr(cli_auth.sys, "stdin", stream)
    monkeypatch.setattr(cli_auth.sys, "stderr", stream)
    monkeypatch.setattr(cli_auth.webbrowser, "open", opened.append)
    cli_auth._open_browser("https://alterlab.io/agent/approve?code=X")
    assert bool(opened) is opens


def test_sdk_without_a_key_names_login_and_signup(keyless):
    with pytest.raises(ValueError) as exc:
        alterlab.AlterLab()
    assert "alterlab login" in str(exc.value)
    assert "utm_source=python-sdk&utm_medium=sdk&utm_campaign=missing-key" in str(
        exc.value
    )
    assert keyless.requests == []


def test_mcp_collects_a_claimed_trial_after_a_401(keyless):
    cli_auth.write_private(
        cli_trial._path(), {**_trial_body(), "code_verifier": "v" * 64}
    )
    keyless.scrape = lambda key: (
        (200, {"content": "# mine"})
        if key == "sk_live_CLAIMED"
        else (401, {"detail": "Invalid API key"})
    )
    keyless.exchange = (200, {"status": "claimed", "key": "sk_live_CLAIMED"})
    reply = mcp_stdio.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "alterlab_scrape",
                "arguments": {"url": "https://e.com"},
            },
        }
    )
    assert reply["result"]["isError"] is False
    assert "# mine" in reply["result"]["content"][0]["text"]


def test_help_and_mcp_instructions_name_the_hands_package():
    assert "npm i -g alterlab-hands" in cli.build_parser().format_help()
    assert "npm i -g alterlab-hands" in mcp_stdio.INSTRUCTIONS
