# AlterLab Python SDK

[![PyPI](https://img.shields.io/pypi/v/alterlab?logo=pypi&logoColor=white)](https://pypi.org/project/alterlab/) [![downloads](https://img.shields.io/pypi/dm/alterlab)](https://pypi.org/project/alterlab/) [![license](https://img.shields.io/badge/license-MIT-blue)](https://github.com/RapierCraftStudios/alterlab-sdks/blob/main/LICENSE) [![source](https://img.shields.io/badge/source-GitHub-181717?logo=github)](https://github.com/RapierCraftStudios/alterlab-sdks/tree/main/python)

Official Python client for AlterLab: search, read and extract the live web, with automatic fallback from direct fetch to full browser rendering. Pay only for successful requests.

**[Get a free API key](https://alterlab.io/signup?utm_source=pypi&utm_medium=readme&utm_campaign=alterlab)**: up to 5,000 free requests, no card required.

Need actions on websites too, such as signing in, filling forms or clicking through steps? [AlterLab Hands](https://www.npmjs.com/package/alterlab-hands) lets your AI tool do them in your own Chrome, with your approval: `npm i -g alterlab-hands` (free, early release).

## Installation

```bash
pip install alterlab
```

## Quick Start

```python
import asyncio
from alterlab import AlterLab

async def main():
    # Reads ALTERLAB_API_KEY, or the key saved by `alterlab login`.
    async with AlterLab() as client:
        result = await client.scrape("https://example.com", formats=["markdown"])
        print(result["content"]["markdown"])

asyncio.run(main())
```

Output (the page text for `https://example.com`):

```text
Example Domain

This domain is for use in documentation examples without needing permission. Avoid use in operations.
```

See pricing (`alterlab.io/pricing`) and the benchmark (`alterlab.io/benchmark`).

Prefer synchronous code? Use the sync wrapper:

```python
from alterlab import AlterLabSync

with AlterLabSync() as client:
    result = client.scrape("https://example.com", formats=["markdown"])
    print(result["content"]["markdown"])
```

### Drop-in `requests` replacement

Already have code written against the [`requests`](https://requests.readthedocs.io/)
library? Swap the import line and keep the rest of your code unchanged — every call is
routed through AlterLab, with automatic fallback from direct fetch to full browser
rendering, instead of a bare socket connection, with no new backend endpoint involved.

```python
from alterlab import requests  # instead of: import requests

# Reads ALTERLAB_API_KEY from the environment on first call.
response = requests.get("https://example.com", headers={"X-Custom-Header": "value"})
print(response.status_code)
print(response.text)

data = requests.post(
    "https://api.example.com/thing",
    json={"key": "value"},
).json()
```

No `ALTERLAB_API_KEY` in your environment, or want to set the key explicitly?

```python
from alterlab import requests

requests.configure(api_key="YOUR_API_KEY")
response = requests.get("https://example.com")
```

Supported: `requests.get`, `.post`, `.put`, `.patch`, `.delete`, `.request(method, url, ...)`,
with `params=`, `json=`, `data=`, `headers=`, and `timeout=` matching `requests`' own call
signature. The returned `Response` object exposes `.status_code`, `.text`, `.content`,
`.headers`, `.url`, `.json()`, `.ok`, and `.raise_for_status()`.

**Note**: AlterLab's own exceptions (`AlterLabAPIError` and subclasses like
`AuthenticationError`, `InsufficientFundsError`, `RateLimitError`) propagate directly from
these calls rather than being wrapped in `requests.exceptions` types — catch
`alterlab.AlterLabAPIError` instead of `requests.exceptions.HTTPError`. This includes
`.raise_for_status()`: for a 4xx/5xx status returned by the *target site* through an
otherwise-successful scrape, it raises `alterlab.AlterLabHTTPError` (a subclass of
`AlterLabAPIError`, with a `.status_code` attribute) — not `requests.exceptions.HTTPError`.

## Command line

The `alterlab` CLI ships with the SDK (MIT licensed). Install it with `pipx install alterlab`,
`uvx alterlab ...` or `pip install alterlab` (add `keyring` to store the key in the OS keychain).

First result, no account:

```bash
pip install alterlab
alterlab scrape https://example.com      # or: npx alterlab-cli scrape https://example.com
```

With no key configured, `scrape`, `extract`, `screenshot` and `fetch` run on a free trial: the
result goes to stdout, and one line on stderr says the trial was used, how many calls it includes
and how to keep it. The trial is stored next to the login key (OS keychain, or
`~/.config/alterlab/trial.json`, owner-readable only); the SDKs never use it. Its limits are set
by the API. There is one trial per machine: when it expires or is used up, claim it or sign in. If
you open the claim link, tick the box to connect your agent and choose "Claim and connect my
agent", the next command collects your account key by itself. A claim replaces the trial key, so
if the page showed you the new key instead, set `ALTERLAB_API_KEY` to it or run `alterlab login`. `alterlab init` and `alterlab mcp` use the same single trial. No trial is started when `CI` is set or
`ALTERLAB_API_KEY` is set but empty; `ALTERLAB_NO_TRIAL=1` turns it off.

Sign up or connect an existing account in one browser approval, nothing to paste:

```bash
alterlab login                           # opens the approval page; the key is saved, never printed
alterlab scrape https://example.com -f md --estimate
alterlab crawl https://example.com --max 50 --max-cost 0.50 | jq .url
cat urls.txt | alterlab batch
alterlab search "web scraping" --content
alterlab extract https://shop.example/item --profile product
alterlab fetch https://example.com       # direct fetch first, AlterLab only if blocked
```

Data commands stream NDJSON (or markdown) to stdout and print the cost to stderr.
`--estimate` prints the quote and exits; `--max-cost USD` is a hard cap.

No account needed: `alterlab detect <url>`, `alterlab doctor <url>`, `alterlab md <file|url>`,
`alterlab robots <url>`.

Agents: `claude mcp add alterlab -- uvx alterlab mcp` runs a local stdio MCP server;
`alterlab skill install` installs the agent skill.

`alterlab routing-policy [--agent claude|codex|agents|cursor|copilot|windsurf] [--domains a.com,b.org] [--dir PATH] [--print|--dry-run] [--yes]` writes the "use AlterLab for web tasks" policy into the client's project instructions file (`CLAUDE.md`, `AGENTS.md`, `.cursor/rules/alterlab.mdc`, ...). Re-running replaces the marked block in place; all other content is kept. `--print`/`--dry-run` shows the target path and block without writing; in an interactive terminal the command asks before writing unless `--yes` is given. The output says whether the file was created, updated or unchanged.

## Methods

### `scrape(url, **kwargs)`

Scrape a single URL. Supports all scraping modes and automatic async job polling.

Sync downgrades are followed automatically: if a synchronous `scrape()` outruns the sync window and the API answers `202` with `sync_downgraded`, the SDK polls the job and returns the real result. Only `sync=False` returns the raw job envelope; a poll timeout raises `alterlab.client.JobTimeoutError` (with `job_id` and `poll_url`).

```python
# Simple HTML scraping
result = await client.scrape("https://example.com")

# JavaScript rendering
result = await client.scrape("https://example.com", mode="js")

# With output formats
result = await client.scrape(
    "https://example.com",
    formats=["markdown", "text"],
)

# Structured extraction with a profile
result = await client.scrape(
    "https://example.com/product",
    extraction_profile="product",
)

# Structured extraction with a JSON schema
result = await client.scrape(
    "https://example.com/product",
    extraction_schema={
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "price": {"type": "number"},
        },
    },
)
```

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `url` | `str` | required | URL to scrape |
| `mode` | `str` | `"auto"` | Scraping mode: `auto`, `html`, `js`, `pdf`, `ocr` |
| `sync` | `bool` | `True` | Wait for result (False returns job_id immediately) |
| `response` | `Optional[Literal["full", "minimal"]]` | `None` | `"minimal"` returns only content, status, url, cost and warnings (server default for MCP, agent and keyless keys) |
| `sync_policy` | `Literal["auto", "wait_until_deadline"]` | `"auto"` | `auto` preserves early 202 handoffs; `wait_until_deadline` waits through tier boundaries until terminal completion or the server's 85-second safe deadline (requires `sync=True`) |
| `formats` | `list` | `None` | Output formats: `text`, `json`, `json_v2`, `html`, `markdown`, `rag` |
| `extraction_schema` | `dict` | `None` | JSON Schema for structured extraction |
| `extraction_prompt` | `str` | `None` | Natural language extraction instructions |
| `extraction_profile` | `str` | `None` | Pre-built profile: `auto`, `product`, `article`, `job_posting`, `faq`, `recipe`, `event` |
| `advanced` | `AdvancedOptions` | `None` | Advanced scraping options (see below) |
| `cost_controls` | `CostControls` | `None` | Cost control parameters (see below) |
| `force_refresh` | `bool` | `False` | Bypass cache |
| `evidence` | `bool` | `False` | Include provenance for extracted fields |

### `crawl(url, **kwargs)`

Start a multi-page website crawl. Returns immediately with a `crawl_id` for polling.

```python
crawl = await client.crawl(
    "https://example.com",
    max_pages=200,
    max_depth=2,
    include_patterns=["/blog/*"],
    formats=["markdown"],
)
print(f"Crawl ID: {crawl['crawl_id']}")
print(f"Estimated pages: {crawl['estimated_pages']}")
```

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `url` | `str` | required | Starting URL |
| `max_pages` | `int` | `50` | Maximum pages to scrape (1-100,000) |
| `max_depth` | `int` | `3` | Maximum link-following depth (0-50) |
| `include_patterns` | `list[str]` | `None` | Glob patterns to include (e.g. `["/products/*"]`) |
| `exclude_patterns` | `list[str]` | `None` | Glob patterns to exclude |
| `formats` | `list` | `None` | Output formats per page |
| `extraction_schema` | `dict` | `None` | JSON Schema for extraction on each page |
| `extraction_profile` | `str` | `None` | Extraction profile for each page |
| `webhook_url` | `str` | `None` | URL for `crawl.completed` webhook |
| `respect_robots` | `bool` | `True` | Respect robots.txt |
| `include_subdomains` | `bool` | `False` | Follow links to subdomains |
| `cost_controls` | `dict` | `None` | `{"max_credits": N, "max_tier": "2"}` |

### `crawl_and_wait(url, **kwargs)`

Start a crawl and poll until completion. Returns all page results.

```python
results = await client.crawl_and_wait(
    "https://example.com",
    max_pages=50,
    formats=["markdown"],
    poll_timeout=300.0,
)
print(f"Status: {results['status']}")
print(f"Pages scraped: {results['completed']}")
for page in results.get("pages", []):
    print(f"  {page['url']}: {page['status']}")
```

### `get_crawl(crawl_id, include_results=False)`

Check crawl progress. Pass `include_results=True` to get per-page scrape results.

```python
status = await client.get_crawl(crawl_id)
print(f"{status['completed']}/{status['total']} pages done")
```

### `cancel_crawl(crawl_id)`

Cancel a running crawl. Credits for unprocessed pages are refunded.

```python
result = await client.cancel_crawl(crawl_id)
print(f"Refunded {result['credits_refunded']} credits")
```

### Concurrency

`scrape()` calls from one client are queued per registrable domain so an
`asyncio.gather(*[client.scrape(u) for u in urls])` does not burst a whole list at
one site. By default at most 3 calls per domain (`a.example.com` and
`b.example.com` share a lane) and 100 calls overall are in flight; the rest wait
locally. A 429 with `Retry-After` pauses that domain's queue for the given time.
Pass `max_concurrency_per_domain=0` and/or `max_concurrency=0` to opt out.

```python
client = AlterLab(api_key="YOUR_API_KEY", max_concurrency_per_domain=3)
```

### `scrape_many(items, *, batch_threshold=20, poll_interval=2.0, timeout=600.0, queue_over_limit=True)`

Scrape a list with index-aligned results: each slot is the scrape result or the
exception it raised. Items are URLs or dicts of `scrape()` keyword arguments. Up
to 20 items run through the limiter above; larger lists are submitted to
`POST /api/v1/batch` with `queue_over_limit=True` (in chunks of 100) and polled
until done, so server-side queueing paces them. `AlterLabSync.scrape_many` is the
blocking equivalent.

```python
urls = ["https://example.com/a", "https://example.com/b"]
results = await client.scrape_many(urls)
for url, r in zip(urls, results):
    if isinstance(r, Exception):
        print(url, "failed:", r)
```

### `batch_scrape(requests, webhook_url=None, queue_over_limit=None, ...)`

`queue_over_limit=False` rejects items over your concurrency limit in
`rejected_items` instead of queueing them (the server default is to queue).

Submit multiple scrape requests as a batch.

```python
batch = await client.batch_scrape([
    {"url": "https://example.com/page1", "mode": "html"},
    {"url": "https://example.com/page2", "mode": "js"},
])
for job_id in batch["job_ids"]:
    result = await client.wait_for_job(job_id)
```

### `search(query, **kwargs)`

Vendor-neutral search with page content by default. A plain `search("query")` runs
`engine="auto"` on `/v1/search`: results are aggregated and ranked from multiple leading search
sources, deduplicated, and returned at exactly `num_results` when enough exist. Each result page
comes back as concise markdown with a per-result `content_status` (`scrape_results=True`,
`concise=True`, `mode="standard"`). The query is a flat $0.001; each fetched page bills at its
fetch tier. Pass `scrape_results=False` for the result list only. The SDK default engine is
`auto`, the same as the REST API default. Other `engine` values are deprecated legacy modes kept
for existing integrations; omit `engine` in new code.

```python
results = client.search("headless browsers")  # aggregated, with content
for item in results["results"]:
    print(item["rank"], item["title"], item["url"], item["content_status"])
```

With `scrape_results`, pass `sync=True` to wait up to ~30s and get content in one call; on timeout the
response is a 202 with `next_action` (poll the search id).

`scrape_results`, `domain` and `time_range` are still served by the `/v1/search` alias, so
requests that use them are sent there. The response is the JSON of the endpoint used: `organic_results` from
`/v1/serp`, `results` from the alias. See the migration guide at `alterlab.io/docs/migrations/search-to-serp` for details.

### `geocode(query, near=None, city=None, country=None, max_results=5)`

Resolve an informal address or landmark description (for example "Lalbagh Botanical Garden")
to ranked coordinates. Charged as one search query; refunded when no candidate is found. Coverage: the OpenStreetMap extract currently covers India only; outside India results come from web search alone and are less reliable.

```python
res = client.geocode("Lalbagh Botanical Garden", city="Bengaluru", country="in")
best = res["candidates"][0]
print(best["lat"], best["lng"], best["confidence"], best["source_url"])
```

`near` takes `{"lat": .., "lng": ..}` or a `(lat, lng)` pair. Candidates carry `confidence` (0-1),
`source`, `source_url` and `corroborated_by`; types are in `alterlab.types` (`GeocodeResponse`).

### `research(query, **options)` and the research job methods

Budgeted deep research on your own model key (BYOK; a missing key returns `byok_key_required`
and charges nothing). Every claim in the result carries citations.

```python
job = await client.research(
    "Which EU countries ban fur farming?",
    effort="standard",
    max_cost_microcents=50_000,
    output="both",
)
job = await client.wait_for_research(job["id"])  # returns on completed / completed_partial / failed / cancelled
print(job["status"], job["cost"], job["result"])
```

Also: `get_research(id)`, `cancel_research(id)`, `research_events(id, last_event_id=None)`
(progress events, resumable), and for `plan_first=True` jobs `get_research_plan(id)`,
`update_research_plan(id, plan)` and `approve_research(id, plan=None)`. Every method has a sync
twin on `AlterLabSync`. See the API reference (`alterlab.io/docs/api/research`).

### `batch_search(queries, **kwargs)` and `get_batch_search(batch_id)`

Submit and poll a batch of search queries. Each query is billed at the per-query search rate.

### `feedback(category, tried, happened, expected=None, job_id=None)`

Tell AlterLab what was hard. Returns `cluster_key` and `status_url`. Never include customer data.

```python
result = client.feedback("blocked", "mode=auto", "empty body with 200", job_id="job_123")
print(result["cluster_key"], result["status_url"])
```

CLI (reads `ALTERLAB_API_KEY`; `--job-id` defaults to `$ALTERLAB_LAST_JOB_ID`):

```bash
alterlab feedback --category blocked --message "empty body with 200" --job-id job_123
```

### `estimate_cost(url, **kwargs)`

Get a cost estimate before scraping.

```python
estimate = await client.estimate_cost("https://example.com", mode="js")
print(f"Estimated: {estimate['estimated_credits']} credits")
print(f"Max possible: {estimate['max_possible_credits']} credits")
```

### `get_usage()`

Check your balance and usage stats. All monetary values are in **microcents** (1,000,000 = $1.00).

```python
usage = await client.get_usage()
balance = usage['balance_microcents'] / 1_000_000
print(f"Balance: ${balance:.4f}")
print(f"Account tier: {usage['account_tier']}")
print(f"Entitlement source: {usage['entitlement_source']}")
print(f"Used this month: ${usage['credits_used_month'] / 1_000_000:.4f}")
print(f"Period: {usage['period_start']} to {usage['period_end']}")
```

### `wait_for_job(job_id, **kwargs)`

Poll an async job until completion with exponential backoff.

```python
# Start async scrape
response = await client.scrape("https://example.com", sync=False)
result = await client.wait_for_job(response["job_id"])
```

### `get_job_status(job_id, wait=0)`

Check job status. Returns immediately by default; pass `wait` (seconds, `>= 0`) to
have the server hold the request until the job finishes or the window elapses.

```python
status = await client.get_job_status(job_id)
print(f"Status: {status['status']}")

# Long-poll for up to 20 seconds
status = await client.get_job_status(job_id, wait=20)
```

### Queue position, ETA and `queue_timeout`

While a job waits to start, `get_job_status()` returns a `queue` object
(`alterlab.transport.QueueInfo`): `position` (1 = next), `estimated_start_at` (ISO-8601, or
`None` when no estimate exists yet) and `source` (`"dispatch"` or `"overflow"`).
It is `None` once the job runs. `get_batch_status()` returns a batch-level
`queue` (`alterlab.transport.BatchQueueSummary`): `queued`, `parked`, `next_position` and
`latest_estimated_start_at`. Both responses stay plain dicts at runtime;
`alterlab.types.JobStatusResponse` types the job body.

A job that never starts within the queue bound fails with
`error_code == "queue_timeout"` (`"queue_expired"` for the batch overflow wait;
see `alterlab.QUEUE_TIMEOUT_CODES`). It was not run and was refunded.
`wait_for_job()` raises it as `JobFailedError` with `retryable=True` and
`retry_after_s`; resubmit after that wait:

```python
from alterlab import JobFailedError, QUEUE_TIMEOUT_CODES

try:
    result = await client.wait_for_job(job_id, server_wait=20)
except JobFailedError as e:
    if e.error_code in QUEUE_TIMEOUT_CODES:
        await asyncio.sleep(e.retry_after_s or 60)
        ...  # resubmit
```

Do not poll many job ids in a loop. For one job, long-poll with
`get_job_status(job_id, wait=N)` (the server caps `N`). For a batch, pass
`webhook_url` to `batch_scrape()` to get one `batch.completed` webhook, or poll
`get_batch_status(batch_id, include="counts")` alone.

## Configuration

### `AdvancedOptions`

Fine-grained control over scraping behavior with credit cost implications.

```python
from alterlab import AdvancedOptions

advanced = AdvancedOptions(
    render_js=True,       # +3 credits — headless browser rendering
    screenshot=True,      # +1 credit — full-page screenshot (requires render_js)
    markdown=True,        # Free — convert to markdown
    generate_pdf=True,    # +2 credits — generate PDF (requires render_js)
    ocr=True,             # +5 credits — extract text from images
    use_proxy=True,       # +1 credit — premium proxy
    wait_condition="networkidle",  # domcontentloaded | networkidle | load
)

result = await client.scrape("https://example.com", advanced=advanced)
```

### `CostControls`

Set spending limits and optimization preferences.

```python
from alterlab import CostControls

controls = CostControls(
    max_credits=5,     # Hard credit limit for this request
    max_tier="2",      # Don't escalate beyond tier 2
    prefer_cost=True,  # Optimize for lowest cost
    prefer_speed=True, # Optimize for fastest response
    fail_fast=True,    # Fail immediately if limits would be exceeded
    fallback_on_block=False,  # Opt-in: if a forced browser render hits a verification screen or timeout, retry once at T3/T3.5
)

result = await client.scrape("https://example.com", cost_controls=controls)
```

## Browser actions

Run a sequence of browser actions after page load (max 20, requires `render_js=True`).
Build them with the typed `Actions` helpers; constraint violations raise `ValueError`
before the request is sent. Raw dicts such as `{"type": "click", "selector": "..."}`
are still accepted.

```python
from alterlab import Actions, AdvancedOptions

# Screenshot after actions: click, wait, then capture the resulting page
result = await client.scrape(
    "https://example.com/products",
    advanced=AdvancedOptions(render_js=True),
    actions=[
        Actions.dismiss_consent(),
        Actions.click("button.load-more"),
        Actions.wait(milliseconds=1000),
        Actions.evaluate("document.title"),
        Actions.screenshot(full_page=True),
    ],
)

for ar in result["action_results"] or []:
    # Each entry is an ActionResult: a dict with typed attribute access
    print(ar.index, ar.type, ar.success, ar.error)

title = result["action_results"][3].result
screenshot_url = result["action_results"][4].screenshot_url
```

Available builders: `wait`, `wait_for`, `click`, `fill`, `press`, `scroll`,
`infinite_scroll`, `screenshot`, `evaluate`, `dismiss_consent`. Failed actions are
skipped; check `ar.success` and `ar.error` on each result.

### Downloading files

`Actions.download(selector=... | url=...)` captures a file download started by the
page (exactly one of `selector` or `url`; `timeout_ms` 1000-30000, optional
`max_bytes` up to 100 MiB, `frame` only with `selector`; at most 5 per request).
The file is stored privately and the matching action result carries
`ActionResult.artifact` metadata (`artifact_id`, `filename`, `media_type`,
`size_bytes`, `sha256`, `scan_status`, `expires_at`).

Multi-file: `max_files` (1-10) collects several files into
`ActionResult.artifacts`; `max_total_bytes` caps their total size, `quiet_ms`
(100-10000) ends collection after an idle period and `bundle="zip"` also stores
a ZIP, returned as `ActionResult.bundle` (the last three need `max_files > 1`).

```python
result = client.scrape(
    "https://example.com/reports",
    advanced=AdvancedOptions(render_js=True),
    actions=[Actions.click("#export"), Actions.download(selector="a.csv")],
)
artifact = result["action_results"][1].artifact
client.get_artifact(artifact.artifact_id)             # metadata
client.get_artifact_url(artifact.artifact_id)["url"]  # short-lived signed URL
client.download_artifact(artifact.artifact_id, "report.csv")  # saves the file
```

The same methods exist on `AlterLab` (awaitable) and `AlterLabSync`, and as
`alterlab.artifacts.get_artifact(client, id)` etc. The download is fetched
without your API key and written atomically (a failed download leaves no file).

## Convenience Methods

```python
# HTML only (fastest, 1 credit base)
result = await client.scrape_html("https://example.com")

# JavaScript rendering
result = await client.scrape_js("https://example.com", screenshot=True)

# PDF extraction
result = await client.scrape_pdf("https://example.com/doc.pdf")

# OCR
result = await client.scrape_ocr("https://example.com/image.png", language="eng")
```

## Error Handling

```python
from alterlab import (
    AlterLabAPIError,
    AlterLabTimeoutError,
    AlterLabError,
    AuthenticationError,
    InsufficientFundsError,
    RateLimitError,
)

try:
    result = await client.scrape("https://example.com")
except AuthenticationError:
    print("Check your API key, or run `alterlab login` again")
except InsufficientFundsError as e:
    print(f"Add funds at: {e.billing_url}")
except RateLimitError as e:
    print(f"Rate limited. Retry after {e.retry_after}s")
except AlterLabAPIError as e:
    print(f"API error {e.status_code}: {e.detail}")
except AlterLabTimeoutError as e:
    print(f"Job timed out: {e}")
except AlterLabError as e:
    print(f"SDK error: {e}")
```

| Exception | When |
|-----------|------|
| `AuthenticationError` | HTTP 401 — invalid or missing API key |
| `InsufficientFundsError` | HTTP 402 — insufficient balance (has `.billing_url`) |
| `RateLimitError` | HTTP 429 after retries exhausted or `max_retry_wait` reached (has `.retry_after`, `.scope`, `.limit`, `.account_tier`, `.docs_url`, `.rate_limit_*`, `.hint`; `None` for edge 429s without the canonical body). For `.error_code == "repeat_failure_backoff"` (the same request failed the same way several times in a row; no credits charged) it also has `.consecutive_failures`, `.outcome_class` and `.failure_code`: retry after `.retry_after`, with different request options, or with `force_refresh=True` |
| `AlterLabAPIError` | Other HTTP 4xx/5xx from the API (has `.status_code`, `.detail` and `.hint`) |
| `JobFailedError` | Polled job ended `failed`, `rejected` or `cancelled` (has `.job_id`, `.status`, `.hint`) |
| `AlterLabTimeoutError` | Async job polling exceeded timeout |
| `AlterLabValidationError` | Invalid parameters (e.g. `screenshot=True` without `render_js`) |
| `JobExpiredError` | Job result expired (1-hour TTL) — resubmit the request |
| `AlterLabHTTPError` | `requests`-compat `.raise_for_status()` — 4xx/5xx from the *target site*, not the API (has `.status_code`) |
| `AlterLabError` | Base class for all SDK errors |

All typed exceptions (`AuthenticationError`, `InsufficientFundsError`, `RateLimitError`,
`AlterLabHTTPError`) are subclasses of `AlterLabAPIError` — existing `except AlterLabAPIError`
blocks still catch them.

### Retry hints

When a request forces browser rendering (`render_js=True` or `force_tier="4"`) and the page
returns a verification screen or does not finish loading in time, the error carries a `hint`
(`{"code": "render_js_auto", "reason": "challenge" | "timeout", "message": ...}`). It is on
`AlterLabAPIError.hint` (failed sync scrape), `JobFailedError.hint` (failed polled job), and in
a failed crawl page's `error`. `get_error_hint()` reads any of them:

```python
from alterlab import AdvancedOptions, AlterLabAPIError, get_error_hint

try:
    result = await client.scrape(
        "https://example.com", advanced=AdvancedOptions(render_js=True)
    )
except AlterLabAPIError as e:
    hint = get_error_hint(e)
    if hint and hint["code"] == "render_js_auto":
        print(hint["message"])
        result = await client.scrape(
            "https://example.com", advanced=AdvancedOptions(render_js="auto")
        )
```

For pages that only sometimes need a browser, prefer `render_js="auto"` from the start. Keep
`render_js=True` for `screenshot`, `generate_pdf` and browser `actions`.

## Client Options

```python
client = AlterLab(
    api_key="YOUR_API_KEY",                 # Optional — falls back to ALTERLAB_API_KEY env var
    base_url="https://api.alterlab.io",     # Default API URL
    timeout=30,                              # Request timeout (seconds)
    max_retries=3,                           # Retry count for transient failures
    retry_delay=1.0,                         # Initial retry delay (jittered exponential backoff)
    max_retry_wait=60.0,                     # Max total seconds spent waiting between retries (None = no cap)
)
```

429 and 5xx responses are retried with jittered exponential backoff. A `Retry-After` header
is honoured as a minimum wait; if waiting it out would exceed `max_retry_wait`, the
`RateLimitError` is raised immediately with `.retry_after` set so you can schedule the retry.

If `api_key` is omitted, the client resolves the key in this order: the `ALTERLAB_API_KEY` environment variable, the OS keychain (optional `keyring`), then `$XDG_CONFIG_HOME/alterlab/credentials.json` (default `~/.config`), the same lookup as the CLI (`alterlab login` stores the key there). Example with the environment variable:

```python
# With ALTERLAB_API_KEY set in the environment
client = AlterLab()
```

A `ValueError` is raised only if none of those sources has a key. `AlterLabSync` accepts the same `api_key` parameter and env-var fallback.

The client automatically retries on 429 (rate limit) and 5xx errors with exponential backoff and `Retry-After` header support.

## Async Context Manager

Always use the client as a context manager to properly close connections:

```python
async with AlterLab(api_key="YOUR_API_KEY") as client:
    result = await client.scrape("https://example.com")
```

Or close manually:

```python
client = AlterLab(api_key="YOUR_API_KEY")
try:
    result = await client.scrape("https://example.com")
finally:
    await client.close()
```

## Billing & Cost Model

AlterLab uses a **dollar-balance** system. All values in the API are in **microcents** (1,000,000 microcents = $1.00).

### Free Trial

New accounts get up to 5,000 free requests (a one-time $1.00 balance, 1,000,000 microcents). No credit card required.

### Pricing by Tier

| Tier | Name | Cost per Request | Requests per $1 |
|------|------|-----------------|-----------------|
| 1 | Direct fetch | $0.0002 | 5,000 |
| 2 | Full HTTP client | $0.0003 | 3,333 |
| 3 | Managed sessions | $0.002 | 500 |
| 4 | Full browser rendering | $0.004 | 250 |
| 5 | Extended browser sessions | $0.02 | 50 |

Current prices: `alterlab.io/pricing`. Measured results: `alterlab.io/benchmark`.

### Checking Your Balance

```python
usage = await client.get_usage()
balance_usd = usage['balance_microcents'] / 1_000_000
print(f"${balance_usd:.4f} remaining")
```

### Adding Balance

Add funds from the Dashboard Billing page (`alterlab.io/dashboard/billing`).

## Links

- Dashboard (`alterlab.io/dashboard`) — create and revoke API keys
- API Documentation (`alterlab.io/docs`) — Full API reference
- [npm package](https://www.npmjs.com/package/alterlab) — Node.js SDK
