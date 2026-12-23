"""Free trial for the ``alterlab`` CLI when no key is configured.

The key comes from the existing ``POST /api/v1/agent/trial``; the server's issuance,
request and cost limits are the only allowance. It is kept like the login key but under
its own name, so the SDKs never pick it up. One trial per machine: an expired or used-up
record is kept, and the person is asked to claim it or sign in.

A trial is minted with a PKCE ``code_challenge``. If the server supports it and the person
chooses "Claim and connect my agent", the CLI collects the replacement key with the stored
``code_verifier``, which is sent nowhere else.
"""

import base64
import contextlib
import hashlib
import json
import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Optional
from urllib.parse import parse_qs, urlsplit

import httpx

from . import cli_auth
from .client import AlterLabAPIError, AlterLabError

# Commands a trial key can serve: the server only lets it call the scrape routes.
COMMANDS = ("scrape", "extract", "screenshot", "fetch")
KEYRING_USER = "trial-key"
EXCHANGE_PATH = "/api/v1/agent/trial/claim/exchange"
# A claim link outlives its trial by six days.
_CLAIM_AFTER_EXPIRY = timedelta(days=6)

_LOGIN = "run `alterlab login` (free account, the key is saved for you)"
# A claim replaces the key, and with the hand-back off the CLI never hears about it.
_PASTE = "set ALTERLAB_API_KEY to the new key shown when you claimed"


class TrialUnavailable(AlterLabError):
    pass


def _path() -> Path:
    return cli_auth._config_path().with_name("trial.json")


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() not in ("", "0", "false")


def _expiry(value: Any) -> Optional[datetime]:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _usable(record: Any) -> bool:
    if not isinstance(record, dict) or not record.get("key"):
        return False
    expires = _expiry(record.get("expires_at"))
    return expires is not None and expires > datetime.now(timezone.utc)


def load() -> Optional[Dict[str, Any]]:
    """The stored trial, expired or not. ``None`` only when this machine has none."""
    kr = cli_auth._keyring()
    if kr is not None:
        try:
            record = json.loads(kr.get_password(cli_auth.KEYRING_SERVICE, KEYRING_USER))
            if isinstance(record, dict):
                return record
        except Exception:
            pass
    try:
        record = json.loads(_path().read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}  # damaged: counts as spent rather than as a reason to mint again
    return record if isinstance(record, dict) else {}


def stored() -> Optional[Dict[str, Any]]:
    """The stored trial, unless the trial is turned off."""
    return None if _refusal() else load()


def active(record: Dict[str, Any]) -> bool:
    return _usable(record)


def _save(record: Dict[str, Any]) -> None:
    kr = cli_auth._keyring()
    if kr is not None:
        try:
            kr.set_password(cli_auth.KEYRING_SERVICE, KEYRING_USER, json.dumps(record))
            return
        except Exception:
            pass
    cli_auth.write_private(_path(), record)


def clear() -> None:
    kr = cli_auth._keyring()
    if kr is not None:
        try:
            kr.delete_password(cli_auth.KEYRING_SERVICE, KEYRING_USER)
        except Exception:
            pass
    try:
        _path().unlink()
    except OSError:
        pass


@contextlib.contextmanager
def _lock() -> Iterator[None]:
    """One mint at a time, so parallel first runs share a trial.

    Also proves the config directory is writable before a trial is spent.
    """
    path = _path().with_name("trial.lock")
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT, 0o600)
    except OSError:
        raise TrialUnavailable(
            f"not logged in, and {path.parent} is not writable to save a free trial: "
            "set ALTERLAB_API_KEY"
        ) from None
    try:
        try:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX)
        except (ImportError, OSError):  # Windows, or no lock support
            pass
        yield
    finally:
        os.close(fd)


def _refusal() -> Optional[str]:
    if "ALTERLAB_API_KEY" in os.environ and not os.environ["ALTERLAB_API_KEY"].strip():
        return "ALTERLAB_API_KEY is set but empty"
    if _flag("ALTERLAB_NO_TRIAL"):
        return "ALTERLAB_NO_TRIAL is set"
    return None


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _mint(http: httpx.Client) -> Dict[str, Any]:
    # Never retried: a retry after a lost response would spend a second issuance.
    verifier = secrets.token_urlsafe(48)
    try:
        resp = http.post(
            "/api/v1/agent/trial",
            json={"code_challenge": _challenge(verifier)},
            headers=cli_auth.cli_headers(),
        )
        if resp.status_code != 201:
            raise TrialUnavailable(
                f"no free trial available right now (HTTP {resp.status_code}): {_LOGIN}"
            )
        body = resp.json()
        record = {
            name: body.get(name)
            for name in ("key", "expires_at", "request_cap", "claim_url")
        }
        # The verifier is only kept for a key the default API can exchange.
        default_api = str(http.base_url).rstrip("/") == cli_auth.DEFAULT_BASE_URL
        if body.get("claim_exchange_url") and default_api:
            record["code_verifier"] = verifier
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        raise TrialUnavailable(
            f"could not start a free trial ({type(exc).__name__}): {_LOGIN}"
        ) from None
    if not _usable(record):
        raise TrialUnavailable(f"could not start a free trial: {_LOGIN}")
    return record


def obtain(
    client: Optional[httpx.Client] = None,
    base_url: str = cli_auth.DEFAULT_BASE_URL,
    requested: bool = False,
) -> Dict[str, Any]:
    """The stored trial, or this machine's first one. Raises ``TrialUnavailable``.

    ``requested`` is True when the person asked for a trial (``init --trial``), which
    CI does not block.
    """
    reason = _refusal()
    record = None if reason else load()
    if record is None:
        if not reason and not requested and os.environ.get("CI"):
            reason = "no free trial is started when CI is set"
        if reason:
            raise TrialUnavailable(
                f"not logged in ({reason}): {_LOGIN} or set ALTERLAB_API_KEY"
            )
        with _lock():
            record = load()
            if record is None:
                with _client(client, base_url) as http:
                    record = _mint(http)
                _save(record)
    if not _usable(record):
        raise TrialUnavailable(f"your free trial has ended: {next_step(record)}")
    return record


@contextlib.contextmanager
def _client(
    client: Optional[httpx.Client], base_url: str = cli_auth.DEFAULT_BASE_URL
) -> Iterator[httpx.Client]:
    if client is not None:
        yield client
        return
    with httpx.Client(base_url=base_url, timeout=30) as http:
        yield http


def collect(
    record: Dict[str, Any], client: Optional[httpx.Client] = None
) -> Optional[str]:
    """Ask once for the key of a claimed trial and save it as the login key.

    ``None`` when there is nothing to collect (not claimed yet, the person kept the key,
    an older server, or a network error); the caller then says what to do next.
    """
    if not record.get("code_verifier"):
        return None
    try:
        # The lock also proves the key can be saved before it is handed out.
        with _lock():
            key = cli_auth.load_key()  # a parallel command collected it first
            if key:
                return key
            current = load()
            if not current or not current.get("code_verifier"):
                return None
            claim = urlsplit(str(current.get("claim_url") or ""))
            token = parse_qs(claim.query).get("t", [""])[0]
            with _client(client) as http:
                resp = http.post(
                    EXCHANGE_PATH,
                    json={"token": token, "code_verifier": current["code_verifier"]},
                    headers=cli_auth.cli_headers(),
                )
            if resp.status_code in (403, 410):  # never deliverable: stop asking
                current.pop("code_verifier")
                current["claim_closed"] = True
                _save(current)
                record.pop("code_verifier")
                record["claim_closed"] = True
                return None
            if resp.status_code != 200:
                return None
            key = resp.json().get("key")
            if not isinstance(key, str) or not key:
                return None
            where = cli_auth.store_key(key)  # delivered once: persist first
            clear()
    except (TrialUnavailable, httpx.HTTPError, ValueError, AttributeError):
        return None
    print(
        f"alterlab: your claimed trial is connected; the key is saved to {where}.",
        file=sys.stderr,
    )
    return key


def next_step(record: Dict[str, Any]) -> str:
    """What the person can do when the trial cannot serve a call."""
    if record.get("claim_closed"):
        return f"{_LOGIN}, or {_PASTE}"
    url = record.get("claim_url")
    expires = _expiry(record.get("expires_at"))
    if not url or (
        expires and datetime.now(timezone.utc) > expires + _CLAIM_AFTER_EXPIRY
    ):
        return _LOGIN
    if record.get("code_verifier"):
        return (
            f"{_LOGIN}, or claim this trial, tick the box to connect your agent and "
            f'choose "Claim and connect my agent" (the next command picks up the key): '
            f"{url} (already claimed without it? {_PASTE})"
        )
    return f"{_LOGIN}, or claim this trial: {url} (already claimed? {_PASTE})"


def notice(record: Dict[str, Any]) -> str:
    cap = record.get("request_cap")
    calls = f"{cap} calls" if cap else "a limited number of calls"
    return (
        f"alterlab: used the free trial ({calls} in total). "
        f"To keep going {next_step(record)}"
    )


def failure_line(exc: AlterLabAPIError, record: Dict[str, Any]) -> Optional[str]:
    """One line for an error that means the trial cannot serve this call."""
    if exc.status_code == 401:
        # Only an unexpired trial key is ever sent, so it was replaced or revoked:
        # asking for another claim would be wrong.
        return (
            "alterlab: the free trial key was replaced by a claim, or revoked: "
            f"{_LOGIN}, or {_PASTE}"
        )
    reason = {
        402: "the free trial is used up",
        403: "this is not included in the free trial",
        429: "the free trial is rate limited",
    }.get(exc.status_code)
    if reason is None:
        return None
    return f"alterlab: {reason}: {next_step(record)}"
