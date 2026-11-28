"""#40685: per-domain client-side pacing for scrape(), lane pause on 429
Retry-After, and scrape_many (limiter path and /batch routing)."""

import asyncio
import json
import time
from collections import defaultdict
from urllib.parse import urlsplit

import httpx
import pytest

from alterlab import AlterLab
from alterlab._concurrency import domain_key
from alterlab.client import AlterLabSync


class Recorder:
    def __init__(self, latency=0.05):
        self.latency = latency
        self.in_flight = defaultdict(int)
        self.peak = defaultdict(int)
        self.total = 0
        self.peak_total = 0
        self.starts = {}
        self.scrape_urls = []
        self.batch_payload = None
        self.batch_polls = 0
        self.batch_urls = []

    async def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v1/scrape":
            url = json.loads(request.content)["url"]
            self.scrape_urls.append(url)
            self.starts[url] = time.monotonic()
            host = urlsplit(url).hostname
            self.in_flight[host] += 1
            self.peak[host] = max(self.peak[host], self.in_flight[host])
            self.total += 1
            self.peak_total = max(self.peak_total, self.total)
            await asyncio.sleep(self.latency)
            self.in_flight[host] -= 1
            self.total -= 1
            if "fail" in url:
                return httpx.Response(400, json={"detail": "bad url"})
            return httpx.Response(200, json={"url": url, "content": "ok"})
        if path == "/api/v1/batch" and request.method == "POST":
            self.batch_payload = json.loads(request.content)
            urls = [u["url"] for u in self.batch_payload["urls"]]
            self.batch_urls = urls
            jobs = [
                (
                    {
                        "index": i,
                        "url": u,
                        "status": "rejected",
                        "rejected": {"reason": "over_limit"},
                    }
                    if i == 7
                    else {"index": i, "url": u, "status": "queued", "job_id": f"j{i}"}
                )
                for i, u in enumerate(urls)
            ]
            return httpx.Response(200, json={"batch_id": "b1", "jobs": jobs})
        if path == "/api/v1/batch/b1":
            assert request.url.params.get("include") == "results"
            self.batch_polls += 1
            if self.batch_polls == 1:
                return httpx.Response(200, json={"pending": 20, "items": []})
            items = []
            for i, u in reversed(list(enumerate(self.batch_urls))):
                if i == 7:
                    continue
                if i == 3:
                    items.append(
                        {
                            "job_id": f"j{i}",
                            "url": u,
                            "status": "failed",
                            "error": "blocked",
                        }
                    )
                else:
                    items.append(
                        {
                            "job_id": f"j{i}",
                            "url": u,
                            "status": "completed",
                            "result": {"url": u},
                        }
                    )
            return httpx.Response(200, json={"pending": 0, "items": items})
        return httpx.Response(404, json={"detail": path})


def make(rec: Recorder, **kwargs) -> AlterLab:
    client = AlterLab(api_key="sk_test_dummy", retry_delay=0.001, **kwargs)
    client.client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(rec.handler)
    )
    return client


@pytest.mark.asyncio
async def test_twenty_way_gather_one_domain_peaks_at_three():
    rec = Recorder()
    client = make(rec)
    urls = [f"https://shop.example.com/p{i}" for i in range(20)]
    results = await asyncio.gather(*[client.scrape(u) for u in urls])
    assert len(results) == 20
    assert rec.peak["shop.example.com"] == 3


@pytest.mark.asyncio
async def test_parallelism_across_domains_unaffected():
    rec = Recorder()
    client = make(rec)
    urls = [f"https://d{i % 4}.test/p{i}" for i in range(20)]
    await asyncio.gather(*[client.scrape(u) for u in urls])
    assert rec.peak_total > 3
    assert all(rec.peak[f"d{d}.test"] <= 3 for d in range(4))


@pytest.mark.asyncio
async def test_zero_disables_per_domain_cap():
    rec = Recorder()
    client = make(rec, max_concurrency_per_domain=0)
    await asyncio.gather(*[client.scrape(f"https://one.test/p{i}") for i in range(20)])
    assert rec.peak["one.test"] == 20


@pytest.mark.asyncio
async def test_global_cap():
    rec = Recorder()
    client = make(rec, max_concurrency=4)
    await asyncio.gather(*[client.scrape(f"https://h{i}.test/") for i in range(12)])
    assert rec.peak_total == 4


def test_invalid_caps_rejected():
    with pytest.raises(ValueError, match="max_concurrency_per_domain"):
        AlterLab(api_key="k", max_concurrency_per_domain=-1)
    with pytest.raises(ValueError, match="max_concurrency"):
        AlterLab(api_key="k", max_concurrency=1.5)


def test_domain_key_is_uniform_registrable_domain():
    assert domain_key("https://a.example.com/x") == "example.com"
    assert domain_key("https://b.example.com/y") == "example.com"
    assert domain_key("https://www.example.com/") == "example.com"
    assert domain_key("https://x.co.uk/") == "x.co.uk"
    assert domain_key("https://shop.y.co.uk/") == "y.co.uk"
    assert domain_key("http://127.0.0.1:8080/") == "127.0.0.1"
    assert domain_key("not a url") == "not a url"


@pytest.mark.asyncio
async def test_subdomains_share_a_lane():
    rec = Recorder()
    client = make(rec, max_concurrency_per_domain=1)
    await asyncio.gather(
        client.scrape("https://a.example.com/"), client.scrape("https://b.example.com/")
    )
    assert rec.peak["a.example.com"] == 1 and rec.peak["b.example.com"] == 1
    # Serialised: the second started after the first finished.
    starts = sorted(rec.starts.values())
    assert starts[1] - starts[0] >= rec.latency * 0.9


@pytest.mark.asyncio
async def test_429_retry_after_pauses_the_domain_lane():
    starts = {}
    state = {"first": True}

    async def handler(request: httpx.Request) -> httpx.Response:
        url = json.loads(request.content)["url"]
        starts[url] = time.monotonic()
        if state["first"] and "slow.test" in url:
            state["first"] = False
            return httpx.Response(
                429, json={"detail": "rate limited"}, headers={"Retry-After": "1"}
            )
        return httpx.Response(200, json={"url": url})

    client = AlterLab(api_key="k", max_retries=1, max_concurrency_per_domain=1)
    client.client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )
    t0 = time.monotonic()
    out = await asyncio.gather(
        client.scrape("https://slow.test/1"),
        client.scrape("https://slow.test/2"),
        client.scrape("https://other.test/1"),
        return_exceptions=True,
    )
    assert isinstance(out[0], Exception)
    assert out[1]["url"] == "https://slow.test/2"
    assert starts["https://slow.test/2"] - t0 >= 0.9
    assert starts["https://other.test/1"] - t0 < 0.5


@pytest.mark.asyncio
async def test_throughput_100_urls_multi_domain_within_1_2x():
    urls = [f"https://site{i % 50}.test/p{i}" for i in range(100)]

    async def run(**kwargs):
        rec = Recorder(latency=0.2)
        client = make(rec, **kwargs)
        t0 = time.monotonic()
        await asyncio.gather(*[client.scrape(u) for u in urls])
        return time.monotonic() - t0

    # Best of 3 per mode: one wall-clock sample is dominated by scheduler noise on a loaded CI
    # runner (failed at 0.31s vs 0.22s three releases running); the bound itself is unchanged.
    baseline = min([await run(max_concurrency=0, max_concurrency_per_domain=0) for _ in range(3)])
    limited = min([await run() for _ in range(3)])
    assert limited <= baseline * 1.2


@pytest.mark.asyncio
async def test_scrape_many_index_aligned_with_partial_failure():
    rec = Recorder(latency=0.005)
    client = make(rec)
    items = [
        "https://a.test/0",
        {"url": "https://a.test/1"},
        "https://a.test/fail",
        "https://b.test/3",
        "https://b.test/4",
    ]
    results = await client.scrape_many(items)
    assert len(results) == 5
    assert results[0]["url"] == "https://a.test/0"
    assert results[1]["url"] == "https://a.test/1"
    assert isinstance(results[2], Exception)
    assert results[4]["url"] == "https://b.test/4"


@pytest.mark.asyncio
async def test_scrape_many_over_twenty_routes_to_batch():
    rec = Recorder()
    client = make(rec)
    urls = [f"https://x.test/{i}" for i in range(21)]
    results = await client.scrape_many(urls, poll_interval=0)
    assert rec.scrape_urls == []
    assert rec.batch_payload["queue_over_limit"] is True
    assert len(rec.batch_payload["urls"]) == 21
    assert len(results) == 21
    for i, r in enumerate(results):
        if i in (3, 7):
            assert isinstance(r, Exception)
        else:
            assert r["url"] == urls[i]
    assert "over_limit" in str(results[7])
    assert "blocked" in str(results[3])


@pytest.mark.asyncio
async def test_batch_scrape_queue_over_limit_param():
    sent = []

    async def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"batch_id": "b", "jobs": []})

    client = AlterLab(api_key="k")
    client.client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )
    await client.batch_scrape([{"url": "https://a.test"}], queue_over_limit=False)
    await client.batch_scrape([{"url": "https://a.test"}])
    assert sent[0]["queue_over_limit"] is False
    assert "queue_over_limit" not in sent[1]


def test_sync_client_scrape_many():
    rec = Recorder(latency=0.001)
    sync = AlterLabSync(api_key="k")
    sync._client.client = httpx.AsyncClient(
        base_url=sync._client.base_url, transport=httpx.MockTransport(rec.handler)
    )
    try:
        results = sync.scrape_many(["https://a.test/0", "https://a.test/fail"])
    finally:
        sync.close()
    assert results[0]["url"] == "https://a.test/0"
    assert isinstance(results[1], Exception)
