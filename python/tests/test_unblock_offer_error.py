"""A blocked site AlterLab can take on as custom work raises its own error class."""

import httpx

from alterlab._transport import (
    ERROR_CODES,
    DomainUnblockAvailableError,
    error_class_for,
    typed_fields,
)

BODY = {
    "error_code": "domain_unblock_available",
    "detail": "domain_unblock_available: careem.com blocked every attempt",
    "retryable": False,
}


def test_the_job_code_wins_over_the_422_default():
    code = typed_fields(422, httpx.Response(422, json=BODY))["code"]
    assert code == "domain_unblock_available" and code in ERROR_CODES
    assert error_class_for(code, 422) is DomainUnblockAvailableError


def test_other_job_codes_keep_the_status_default():
    body = {**BODY, "error_code": "anti_bot_blocked"}
    other = typed_fields(422, httpx.Response(422, json=body))
    assert other["code"] != "anti_bot_blocked"
