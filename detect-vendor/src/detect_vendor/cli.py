"""CLI entry point for detect-vendor.

Exit codes: 0 no vendor detected, 1 vendor/challenge detected, 2 error.
"""

import argparse
import json
import re
import sys
from typing import Dict, Optional, Tuple

from detect_vendor.detector import detect, detect_from_response

EXIT_CLEAN = 0
EXIT_DETECTED = 1
EXIT_ERROR = 2

_STATUS_LINE_RE = re.compile(r"^HTTP/\S+\s+(\d{3})\b", re.IGNORECASE)


def _parse_header_lines(lines) -> Dict[str, str]:
    headers: Dict[str, str] = {}
    for line in lines:
        line = line.rstrip("\r\n")
        if not line.strip() or ":" not in line:
            continue
        name, value = line.split(":", 1)
        name, value = name.strip(), value.strip()
        if name in headers:
            headers[name] = f"{headers[name]}, {value}"
        else:
            headers[name] = value
    return headers


def parse_saved_response(text: str) -> Tuple[int, Dict[str, str], str]:
    """Parse a saved HTTP response: ``HTTP/1.1 403 ...``, headers, blank line, body.

    Also accepts a JSON object ``{"status": 403, "headers": {...}, "body": "..."}``.
    Without a status line the status defaults to 200 and the whole text is the body.
    """
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if isinstance(data, dict) and ("headers" in data or "body" in data):
            headers = {str(k): str(v) for k, v in (data.get("headers") or {}).items()}
            return int(data.get("status", 200)), headers, str(data.get("body") or "")

    normalized = text.replace("\r\n", "\n")
    first, _, rest = normalized.partition("\n")
    match = _STATUS_LINE_RE.match(first.strip())
    if not match:
        return 200, {}, text
    head, sep, body = rest.partition("\n\n")
    if not sep:
        head, body = rest, ""
    return int(match.group(1)), _parse_header_lines(head.split("\n")), body


def _load_headers_file(path: str) -> Tuple[Optional[int], Dict[str, str]]:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    stripped = text.lstrip()
    if stripped.startswith("{"):
        data = json.loads(stripped)
        headers = data.get("headers", data) if isinstance(data, dict) else {}
        status = data.get("status") if isinstance(data, dict) else None
        return (int(status) if status else None), {
            str(k): str(v) for k, v in headers.items() if k != "status"
        }
    lines = text.replace("\r\n", "\n").split("\n")
    status = None
    if lines and (m := _STATUS_LINE_RE.match(lines[0].strip())):
        status = int(m.group(1))
    return status, _parse_header_lines(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="detect-vendor",
        description="Identify which anti-bot vendor protects a URL or a saved response. "
        "Exit code: 0 none detected, 1 detected, 2 error.",
    )
    parser.add_argument("url", nargs="?", help="URL to fetch and check (needs network)")
    parser.add_argument(
        "--headers-file",
        metavar="PATH",
        help="Offline: response headers (header lines, optionally with a status line, or JSON)",
    )
    parser.add_argument(
        "--body-file",
        metavar="PATH",
        help="Offline: response body to pair with --headers-file",
    )
    parser.add_argument(
        "--status",
        type=int,
        default=None,
        help="Offline: HTTP status code (default: from the saved response, else 200)",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Offline: read a saved HTTP response (status line, headers, blank line, body) "
        "from stdin. Also used when no URL is given and stdin is piped.",
    )
    parser.add_argument("--json", action="store_true", dest="json_output", help="Output as JSON")
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Request timeout in seconds, URL mode only (default: 30)",
    )
    return parser


def _emit(result, source: str, status: Optional[int], json_output: bool) -> None:
    if json_output:
        print(
            json.dumps(
                {
                    "url": source,
                    "status": status,
                    "detected": result.detected,
                    "vendor": result.provider if result.detected else None,
                    "challenge_type": result.challenge_type.value,
                    "confidence": result.confidence,
                    "details": result.details,
                },
                indent=2,
            )
        )
    elif result.detected:
        print(f"Vendor: {result.provider}")
        print(f"Challenge: {result.challenge_type.value}")
        print(f"Confidence: {result.confidence:.0%}")
    else:
        print("No anti-bot vendor detected")


def main(argv=None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        status: Optional[int] = None
        if args.headers_file:
            file_status, headers = _load_headers_file(args.headers_file)
            body = ""
            if args.body_file:
                with open(args.body_file, "r", encoding="utf-8", errors="replace") as fh:
                    body = fh.read()
            status = args.status or file_status or 200
            result = detect_from_response(status, headers, body)
            source = args.headers_file
        elif args.stdin or (not args.url and not sys.stdin.isatty()):
            status, headers, body = parse_saved_response(sys.stdin.read())
            status = args.status or status
            result = detect_from_response(status, headers, body)
            source = "<stdin>"
        elif args.url:
            result = detect(args.url, timeout=args.timeout)
            source = args.url
        else:
            parser.error("give a URL, --headers-file, or a saved response on stdin")
            return
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(EXIT_ERROR)

    _emit(result, source, status, args.json_output)
    sys.exit(EXIT_DETECTED if result.detected else EXIT_CLEAN)


if __name__ == "__main__":
    main()
