# detect-vendor

Identify which anti-bot vendor is answering a request, from a live URL or a response you already saved. Works offline, needs no account, and exits non-zero when it finds a vendor or challenge, so it drops straight into CI.

**[Get a free API key](https://alterlab.io/signup?utm_source=pypi&utm_medium=readme&utm_campaign=detect-vendor)**: up to 5,000 free requests, no card required. This tool itself needs no account.

```bash
pip install detect-vendor
```

Not on PyPI yet? Install from source:

```bash
pip install "git+https://github.com/RapierCraftStudios/alterlab-sdks.git#subdirectory=detect-vendor"
```

## Use cases

- **CI gate.** Fail a pipeline when a monitored endpoint starts serving a challenge page.
- **Triage a block.** Paste the headers and body of a failing response and see which vendor and challenge type produced it.
- **Crawler preflight.** Check a target before you schedule a crawl against it.

## Examples

### 1. Check a URL

```bash
detect-vendor https://example.com
detect-vendor https://example.com --json
```

### 2. Check a saved response (no network)

Save a raw response (status line, headers, blank line, body) and pipe it in:

```bash
curl -si https://example.com > response.txt
detect-vendor --stdin --json < response.txt

# or headers and body separately
detect-vendor --headers-file headers.txt --body-file body.html
```

`--headers-file` accepts header lines (an optional `HTTP/1.1 403` status line first) or JSON such as `{"status": 403, "headers": {"server": "cloudflare"}}`. A header-only response is valid.

### 3. CI gate using the exit code

Exit codes: `0` nothing detected, `1` a vendor or challenge detected, `2` error.

```bash
if ! detect-vendor https://staging.example.com/health; then
  echo "challenge or vendor detected on the health endpoint" >&2
  exit 1
fi
```

### Python API

```python
from detect_vendor import detect_from_response

result = detect_from_response(403, {"server": "cloudflare", "cf-ray": "8a1-LHR"}, body)
if result.detected:
    print(result.provider, result.challenge_type.value, f"{result.confidence:.0%}")
```

`detect_from_response` makes no network calls. `detect(url)` is a thin wrapper that fetches the URL and passes the response to the same logic. The older `detect_from_response(html, status_code, headers)` argument order still works.

## Supported vendors

| Vendor | Detection method |
|--------|-----------------|
| Cloudflare | JS challenges, Turnstile, managed challenges, block pages |
| DataDome | CAPTCHA delivery, sensor scripts, device verification |
| PerimeterX (HUMAN) | PX challenges, CAPTCHA, hold-button |
| Akamai | Bot Manager sensors, WAF block pages |
| Imperva/Incapsula | JS challenges, soft blocks |
| Kasada | Script markers |
| Shape Security (F5) | Session cookies, script markers |
| AWS WAF | Bot Control JS challenges |
| Radware/ShieldSquare | Bot Manager fingerprinting |
| Alibaba Baxia | AWSC challenge scripts |
| Wordfence | WordPress WAF blocks |
| Warden | Origin challenge shell loading `/wardenAsset/` assets |
| Fastly | CDN block pages |
| CAPTCHA widgets | reCAPTCHA, hCaptcha, FunCaptcha, GeeTest |
| Generic | Access-denied pages, rate limits |

Signatures come from publicly documented vendor headers, cookies and challenge markup. The test fixtures in `tests/fixtures/providers.json` (one positive and one negative case per provider, plus plain pages) are language-neutral JSON.

## Limits and false positives

- Detection is heuristic. A site can run a vendor without exposing any of these markers on a given response, and a clean verdict is not proof that no vendor is present.
- A vendor can serve different responses depending on the client, so the result describes the response you pass in, not the site as a whole.
- A page that merely mentions a vendor (for example a blog post about a WAF) can resemble a signature. The plain-page fixtures guard the common cases; report others as issues.
- Generic CAPTCHA and rate-limit checks are broader than the vendor checks and have lower confidence.
- A saved response must include the headers: body-only input misses vendors identified by headers or cookies.
- This version ships Python only. A JavaScript port is planned and will reuse the same JSON fixtures.

## License

MIT

---

Maintained by AlterLab.
