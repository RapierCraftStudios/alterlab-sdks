"""Client-side pacing for ``scrape()`` and the ``scrape_many`` helper (#40685).

Calls from one client instance are queued per registrable domain (and under a
global cap) so ``asyncio.gather(*[client.scrape(u) for u in urls])`` does not
burst a whole list at one site. The limit is uniform: there is no per-site
table.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import time
from typing import (
    Any,
    AsyncIterator,
    Awaitable,
    Callable,
    Dict,
    List,
    Optional,
    Sequence,
    Union,
)
from urllib.parse import urlsplit

# Generic second-level labels used under 2-letter ccTLDs (e.g. ``co.uk``).
_GENERIC_SECOND_LEVEL = frozenset(
    {"co", "com", "net", "org", "gov", "edu", "ac", "or", "ne", "go"}
)


def domain_key(url: str) -> str:
    """Approximate registrable domain of ``url``, used as the pacing key.

    ``a.example.com`` -> ``example.com``, ``shop.foo.co.uk`` -> ``foo.co.uk``.
    IP literals and single-label hosts are returned as-is; an unparseable URL
    falls back to the raw string.
    """
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return url
    if not host:
        return url
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    host = host.rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    labels = host.split(".")
    if len(labels) <= 2:
        return host
    take = 3 if len(labels[-1]) == 2 and labels[-2] in _GENERIC_SECOND_LEVEL else 2
    return ".".join(labels[-take:])


class _Lane:
    __slots__ = ("active", "waiting", "paused_until")

    def __init__(self) -> None:
        self.active = 0
        self.waiting = 0
        self.paused_until = 0.0


class ScrapeLimiter:
    """Per-domain plus global concurrency limiter; a cap of 0 disables it.

    The ``asyncio.Condition`` is created lazily inside the running loop, so the
    limiter can be built before any loop exists (``AlterLabSync`` drives the
    async client on its own persistent loop).
    """

    def __init__(self, max_concurrency: int, max_concurrency_per_domain: int) -> None:
        self.max_concurrency = max_concurrency
        self.max_concurrency_per_domain = max_concurrency_per_domain
        self._lanes: Dict[str, _Lane] = {}
        self._active = 0
        self._waiting = 0
        self._cond: Optional[asyncio.Condition] = None

    def _condition(self) -> asyncio.Condition:
        if self._cond is None:
            self._cond = asyncio.Condition()
        return self._cond

    def _blocked_for(self, lane: _Lane) -> Optional[float]:
        """None when a slot can start now, else seconds to wait (inf = until notified)."""
        if self.max_concurrency > 0 and self._active >= self.max_concurrency:
            return float("inf")
        if (
            self.max_concurrency_per_domain > 0
            and lane.active >= self.max_concurrency_per_domain
        ):
            return float("inf")
        remaining = lane.paused_until - time.monotonic()
        return remaining if remaining > 0 else None

    @contextlib.asynccontextmanager
    async def slot(self, key: str) -> AsyncIterator[None]:
        """Hold a scrape slot for ``key`` for the duration of the block."""
        if self.max_concurrency <= 0 and self.max_concurrency_per_domain <= 0:
            lane = self._lanes.get(key)
            if lane is not None:
                remaining = lane.paused_until - time.monotonic()
                if remaining > 0:
                    await asyncio.sleep(remaining)
            yield
            return
        lane = self._lanes.setdefault(key, _Lane())
        if self._waiting == 0 and self._blocked_for(lane) is None:
            # Fast path: nobody is queued and a slot is free. asyncio is
            # single-threaded and nothing awaits here, so no lock is needed.
            lane.active += 1
            self._active += 1
        else:
            await self._wait_for_slot(key, lane)
        try:
            yield
        finally:
            lane.active -= 1
            self._active -= 1
            if (
                lane.active == 0
                and lane.waiting == 0
                and lane.paused_until <= time.monotonic()
            ):
                self._lanes.pop(key, None)
            if self._waiting:
                cond = self._condition()
                async with cond:
                    cond.notify_all()

    async def _wait_for_slot(self, key: str, lane: _Lane) -> None:
        cond = self._condition()
        async with cond:
            lane = self._lanes.setdefault(key, lane)
            lane.waiting += 1
            self._waiting += 1
            try:
                while True:
                    wait = self._blocked_for(lane)
                    if wait is None:
                        break
                    try:
                        await asyncio.wait_for(
                            cond.wait(), None if wait == float("inf") else wait
                        )
                    except asyncio.TimeoutError:
                        pass
            finally:
                lane.waiting -= 1
                self._waiting -= 1
            lane.active += 1
            self._active += 1

    def pause(self, key: str, seconds: float) -> None:
        """Hold new starts for ``key`` for ``seconds`` (a 429 Retry-After window)."""
        if not seconds or seconds <= 0:
            return
        lane = self._lanes.setdefault(key, _Lane())
        lane.paused_until = max(lane.paused_until, time.monotonic() + seconds)


_DONE = frozenset({"completed", "succeeded", "success"})
_FAILED = frozenset({"failed", "error", "cancelled", "canceled", "expired"})
_BATCH_MAX = 100


async def run_scrape_many(
    *,
    items: Sequence[Union[str, Dict[str, Any]]],
    scrape: Callable[[Dict[str, Any]], Awaitable[Any]],
    batch_scrape: Callable[[List[Dict[str, Any]], bool], Awaitable[Dict[str, Any]]],
    get_batch_status: Callable[[str, Optional[int]], Awaitable[Dict[str, Any]]],
    get_job_status: Callable[[str], Awaitable[Dict[str, Any]]],
    batch_threshold: int = 20,
    poll_interval: float = 2.0,
    timeout: float = 600.0,
    queue_over_limit: bool = True,
) -> List[Any]:
    """Index-aligned scrape of ``items``; see ``AlterLab.scrape_many``."""
    requests = [{"url": i} if isinstance(i, str) else dict(i) for i in items]
    if len(requests) <= batch_threshold:
        out = await asyncio.gather(
            *[scrape(r) for r in requests], return_exceptions=True
        )
        return list(out)

    results: List[Any] = [None] * len(requests)
    filled = [False] * len(requests)

    def put(slot: int, value: Any) -> None:
        results[slot] = value
        filled[slot] = True

    for start in range(0, len(requests), _BATCH_MAX):
        chunk = requests[start : start + _BATCH_MAX]
        batch = await batch_scrape(chunk, queue_over_limit)
        batch_id = batch["batch_id"]
        slot_by_job: Dict[str, int] = {}
        for job in batch.get("jobs") or []:
            slot = start + job["index"]
            if not job.get("job_id") or job.get("status") == "rejected":
                reason = (job.get("rejected") or {}).get("reason", "rejected")
                put(slot, RuntimeError(f"rejected by batch: {reason}"))
            else:
                slot_by_job[job["job_id"]] = slot
        for item in batch.get("rejected_items") or []:
            slot = start + item["index"]
            if not filled[slot]:
                reason = item.get("reason", "rejected")
                put(slot, RuntimeError(f"rejected by batch: {reason}"))

        deadline = time.monotonic() + timeout
        seen: set = set()
        while True:
            offset: Optional[int] = None
            paused: List[int] = []
            while True:
                status = await get_batch_status(batch_id, offset)
                pending = status.get("pending", 0)
                paused_reason = status.get("paused_reason")
                for item in status.get("items") or []:
                    job_id = item.get("job_id")
                    slot = slot_by_job.get(job_id)
                    if slot is None or job_id in seen:
                        continue
                    st = str(item.get("status", "")).lower()
                    if st in _DONE:
                        seen.add(job_id)
                        result = item.get("result")
                        if result is None:
                            result = (await get_job_status(job_id)).get("result")
                        put(slot, result)
                    elif st in _FAILED or item.get("error"):
                        seen.add(job_id)
                        put(slot, RuntimeError(item.get("error") or f"job {st}"))
                    elif st == "paused":
                        paused.append(slot)
                offset = status.get("next_offset")
                if offset is None:
                    break
            if not pending:
                for slot in paused:
                    put(
                        slot,
                        RuntimeError(
                            f"paused by batch {batch_id}: "
                            f"{json.dumps(paused_reason or 'paused')}"
                        ),
                    )
                break
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Batch {batch_id} did not finish within {timeout}s")
            await asyncio.sleep(poll_interval)
        for slot in slot_by_job.values():
            if not filled[slot]:
                put(slot, RuntimeError(f"no result for batch {batch_id}"))
    return results
