# Changelog

## Unreleased

- Fix: the bundled MCP tool definitions no longer declare `use_proxy: false` as a default, so a client that fills in schema defaults does not forbid proxies by accident.
- Fix (#43091): `scrape(mode="js", actions=[...])` no longer requires `advanced.render_js` (it is set for you), and `AlterLab.scrape` / `AlterLabSync.scrape` show their real keyword parameters instead of `(*args, **kwargs)`.
- Security (#42594): `AlterLabAPIError.response.request.headers` no longer carries the API key. Rotate any API key that may have been logged by an earlier version.
- Add `research()`, `get_research()`, `cancel_research()`, `wait_for_research()`, `research_events()` and the plan methods (async and sync) for `/v1/research`.
- Add `feedback()` (async and sync) for the public agent feedback API and an `alterlab feedback` CLI.
- Add typed queue visibility (#41372): `alterlab.types.JobStatusResponse` (its `queue` typed as the
  generated `alterlab.transport.QueueInfo`; batch `queue` is `alterlab.transport.BatchQueueSummary`)
  and `QUEUE_TIMEOUT_CODES` exported from `alterlab`; `get_job_status()` documents its body as
  `JobStatusResponse` (still a plain `Dict[str, Any]` at runtime and in its hint). Document the `queue` field on job and batch
  status and the `queue_timeout` terminal (`JobFailedError.error_code == "queue_timeout"`,
  retryable, refunded).

## 2.4.4

- docs/registry copy: new PyPI summary and README opening, tier table renamed to capability names with prices from `shared/pricing.py`. No code changes.

## 2.4.3

- Widen the `httpx` requirement from `^0.25.2` (`>=0.25.2,<0.26`) to `>=0.25.2,<1.0` so
  `alterlab` installs next to modern libraries (crewai, chromadb, langchain, llama-index).
- The test suite runs against both ends of the range: httpx 0.25.2 (the locked floor) and the
  latest 0.28.x (CI matrix in `test-sdk-python`).
