"""#41372: typed queue info on job/batch status and the queue_timeout terminal."""

import typing

import httpx
import pytest

import alterlab
from alterlab import QUEUE_TIMEOUT_CODES, AlterLab, JobFailedError
from alterlab import _transport
from alterlab._transport import BatchQueueSummary, QueueInfo
from alterlab.types import JobStatusResponse


def test_types_exported_and_match_generated_transport():
    assert "QUEUE_TIMEOUT_CODES" in alterlab.__all__
    # One definition per name (#41372): no top-level re-export of the queue types.
    for name in ("QueueInfo", "BatchQueueSummary", "JobStatusResponse"):
        assert name not in alterlab.__all__
    assert alterlab.transport.QueueInfo is _transport.QueueInfo is QueueInfo
    assert alterlab.transport.BatchQueueSummary is BatchQueueSummary
    assert alterlab.types.JobStatusResponse is JobStatusResponse
    assert typing.get_type_hints(JobStatusResponse)["queue"] == typing.Optional[QueueInfo]
    assert QueueInfo.__required_keys__ == {"position", "source"}
    assert BatchQueueSummary.__required_keys__ == {"queued", "parked"}
    assert "queue" in typing.get_type_hints(JobStatusResponse)
    assert QUEUE_TIMEOUT_CODES == {"queue_timeout", "queue_expired"}


def _client(handler) -> AlterLab:
    client = AlterLab(api_key="sk_test_dummy")
    client.client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )
    return client


@pytest.mark.asyncio
async def test_get_job_status_passes_queue_through_as_plain_dict():
    queue = {
        "position": 4,
        "estimated_start_at": "2026-11-23T12:00:00Z",
        "source": "dispatch",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"job_id": "j", "status": "queued", "queue": queue}
        )

    client = _client(handler)
    try:
        status = await client.get_job_status("j")
    finally:
        await client.close()
    assert type(status) is dict
    assert status["queue"] == queue


@pytest.mark.asyncio
async def test_queue_timeout_raises_job_failed_error_with_code():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "job_id": "j",
                "status": "failed",
                "error": {
                    "message": "The job did not start in time and was refunded.",
                    "error_code": "queue_timeout",
                },
                "next_action": {
                    "type": "wait",
                    "reason_class": "queue_timeout",
                    "retryable": True,
                    "retry_after_s": 60,
                    "charged": False,
                },
            },
        )

    client = _client(handler)
    try:
        with pytest.raises(JobFailedError) as info:
            await client.wait_for_job("j", poll_interval=0.01, poll_timeout=5)
    finally:
        await client.close()
    err = info.value
    assert err.error_code == "queue_timeout"
    assert err.code == "queue_timeout"
    assert err.error_code in QUEUE_TIMEOUT_CODES
    assert err.retryable is True
    assert err.retry_after_s == 60
    assert err.charged is False
