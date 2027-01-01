"""``alterlab login``: agent signup device flow with keychain key storage (#38951)."""

import json
import os
import sys
import tempfile
import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, Optional

import httpx

DEFAULT_BASE_URL = "https://api.alterlab.io"
KEYRING_SERVICE = "alterlab"
KEYRING_USER = "api-key"
SIGNUP_URL = (
    "https://alterlab.io/signup"
    "?utm_source=python-sdk&utm_medium=sdk&utm_campaign=missing-key"
)
# Mirror of services/api/app/security/agent_signup.py (#40849); kept equal by
# scripts/tests/regression/test_report_hint_sync_40849.py.
DEVICE_FLOW_GATE = (
    "Your very next message to the user must contain the link and the bold code. "
    "Do not start polling, and do not run any other tool, until you have sent it."
)


def device_flow_user_message(verification_uri_complete: str, user_code: str) -> str:
    """Fallback for an API that predates ``user_message``; same template as the API."""
    return (
        "I requested access to AlterLab. Open this link, sign in or create a free account, "
        "and click Approve if the page shows the same code. Only approve if you just started me."
        f"\n\n{verification_uri_complete}\n\n**Approval code: {user_code}**"
    )


def _config_path() -> Path:
    root = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config"
    )
    return Path(root) / "alterlab" / "credentials.json"


def _keyring() -> Any:
    try:
        import keyring  # type: ignore

        return keyring
    except Exception:
        return None


def cli_headers() -> Dict[str, str]:
    """Identify the CLI on every request it makes."""
    from alterlab.client import _SDK_VERSION

    return {
        "User-Agent": f"alterlab-cli/{_SDK_VERSION}",
        "X-AlterLab-Source": f"cli/{_SDK_VERSION}",
    }


def write_private(path: Path, data: Dict[str, Any]) -> None:
    """Write JSON readable by the owner only, never world-readable even briefly."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")  # 0600
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh)
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def store_key(api_key: str) -> str:
    """Persist the key; returns where it went ("keychain" or the file path)."""
    kr = _keyring()
    if kr is not None:
        try:
            kr.set_password(KEYRING_SERVICE, KEYRING_USER, api_key)
            return "keychain"
        except Exception:
            pass
    path = _config_path()
    write_private(path, {"api_key": api_key})
    return str(path)


def load_key() -> Optional[str]:
    """Key lookup order: ``ALTERLAB_API_KEY`` env, keychain, credentials file."""
    env = os.environ.get("ALTERLAB_API_KEY", "").strip()
    if env:
        return env
    kr = _keyring()
    if kr is not None:
        try:
            value = kr.get_password(KEYRING_SERVICE, KEYRING_USER)
            if value:
                return value
        except Exception:
            pass
    try:
        return json.loads(_config_path().read_text()).get("api_key") or None
    except (OSError, ValueError):
        return None


_RETRY_STATUSES = frozenset({429, 502, 503, 504})
_RETRY_ATTEMPTS = 6
_RETRY_DELAY = 2.0
_RETRY_MAX_WAIT = 60.0


def _send_with_retry(http: httpx.Client, method: str, path: str, sleep, **kwargs):
    """Send with the SDK retry policy: jittered backoff, ``Retry-After`` honoured.

    Retries 429/502/503/504 and network errors up to ``_RETRY_ATTEMPTS`` and
    ``_RETRY_MAX_WAIT`` seconds of waiting, then returns the last response (or
    raises the last network error).
    """
    from alterlab.client import _compute_retry_sleep, _parse_retry_after

    waited = 0.0
    for attempt in range(_RETRY_ATTEMPTS):
        last = attempt == _RETRY_ATTEMPTS - 1
        try:
            resp = http.request(method, path, **kwargs)
            retry_after = _parse_retry_after(resp.headers.get("Retry-After"))
            if resp.status_code not in _RETRY_STATUSES:
                return resp
        except (httpx.TimeoutException, httpx.NetworkError):
            if last:
                raise
            resp, retry_after = None, None
        delay = _compute_retry_sleep(attempt, _RETRY_DELAY, retry_after)
        if last or waited + delay > _RETRY_MAX_WAIT:
            if resp is None:
                raise httpx.NetworkError("retry budget exhausted")
            return resp
        waited += delay
        sleep(delay)
    return resp


def _ack(http: httpx.Client, signup_id: str, delivery_id: Any, headers) -> None:
    """Tell the API the key is saved so it drops its redelivery copy (best effort)."""
    if not delivery_id:
        return
    try:
        http.post(
            f"/api/v1/agent/signup/{signup_id}/ack",
            json={"delivery_id": delivery_id},
            headers=headers,
        )
    except httpx.HTTPError:
        pass


def _open_browser(url: str) -> None:
    """Open the approval page when a person is at this terminal with a display."""
    if not url.startswith("https://") or os.environ.get("CI"):
        return
    if not (sys.stdin.isatty() and sys.stderr.isatty()):
        return
    if sys.platform.startswith(("linux", "freebsd")) and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    ):
        return
    try:
        webbrowser.open(url)
    except Exception:  # the link is already printed
        pass


def login(
    email: Optional[str],
    agent_name: str = "alterlab-cli",
    base_url: str = DEFAULT_BASE_URL,
    client: Optional[httpx.Client] = None,
    sleep=time.sleep,
    surface: Optional[str] = None,
) -> int:
    """Run the device flow. The key is stored on arrival and never printed.

    ``email`` may be None: the human then signs in or up in the browser and the request
    binds to the approving account. ``surface`` tags the signup (``alterlab init``: "cli").
    """
    own = client is None
    http = client or httpx.Client(base_url=base_url, timeout=30)
    headers = cli_headers()
    body: Dict[str, Any] = {"agent_name": agent_name}
    if email:
        body["email"] = email
    if surface:
        body["surface"] = surface
    try:
        resp = _send_with_retry(
            http,
            "POST",
            "/api/v1/agent/signup",
            sleep,
            json=body,
            headers=headers,
        )
        if resp.status_code >= 400:
            print(
                f"alterlab: signup failed ({resp.status_code}). Try again later, "
                f"or create an account at {SIGNUP_URL}",
                file=sys.stderr,
            )
            return 1
        start: Dict[str, Any] = resp.json()
        url = start.get("verification_uri_complete") or start["verification_url"]
        message = start.get("user_message") or device_flow_user_message(
            url, start["user_code"]
        )
        # Shown before the first poll (#40849): the human needs the link and code now.
        print(f"{message}\n\n{DEVICE_FLOW_GATE}", file=sys.stderr)
        _open_browser(url)
        deadline = time.monotonic() + int(start.get("expires_in", 600))
        interval = max(1, int(start.get("poll_interval", 5)))
        while time.monotonic() < deadline:
            sleep(interval)
            poll = _send_with_retry(
                http,
                "GET",
                f"/api/v1/agent/signup/{start['signup_id']}",
                sleep,
                headers=headers,
            )
            if poll.status_code >= 400:
                print(f"alterlab: poll failed ({poll.status_code})", file=sys.stderr)
                return 1
            data = poll.json()
            state = data.get("status")
            interval = max(1, int(data.get("poll_interval", interval)))
            if state == "approved":
                key = data.get("api_key")
                if not key:
                    # The key is delivered once; a retry cannot recover it (#38902).
                    print(
                        "alterlab: approved, but the key was already delivered. "
                        "Run `alterlab login` again to get a new one.",
                        file=sys.stderr,
                    )
                    return 1
                where = store_key(key)  # persist before anything else can fail
                _ack(http, start["signup_id"], data.get("delivery_id"), headers)
                from alterlab import cli_trial

                cli_trial.clear()  # the account key replaces the free trial
                print(
                    f"Logged in. Key {data.get('key_prefix', '')}... saved to {where}.\n"
                    "Need actions on websites too (sign in, fill forms)? "
                    "AlterLab Hands: npm i -g alterlab-hands",
                    file=sys.stderr,
                )
                return 0
            if state in ("denied", "expired"):
                print(f"alterlab: signup {state}", file=sys.stderr)
                return 1
        print("alterlab: timed out waiting for approval", file=sys.stderr)
        return 1
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        print(f"alterlab: login failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    finally:
        if own:
            http.close()
