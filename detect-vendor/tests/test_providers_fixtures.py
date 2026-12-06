"""Fixture-driven tests: every provider module has a positive and a negative case.

The cases live in fixtures/providers.json (language-neutral, built from public
vendor signatures only) so a port in another language can reuse them.
"""

import json
import pkgutil
from pathlib import Path

import pytest

import detect_vendor.providers as providers_pkg
from detect_vendor import detect_from_response
from detect_vendor.types import no_challenge

CASES = json.loads((Path(__file__).parent / "fixtures" / "providers.json").read_text())["cases"]
NON_PROVIDER_MODULES = {"base"}


def _ids(cases):
    return [f"{c['provider']}-{c['name']}" for c in cases]


@pytest.mark.parametrize("case", CASES, ids=_ids(CASES))
def test_fixture_verdict(case):
    result = detect_from_response(case["status"], case["headers"], case["body"])
    expect = case["expect"]
    assert result.detected is expect["detected"], result
    if expect["detected"]:
        assert result.provider == expect["vendor"]
        assert result.challenge_type.value == expect["challenge_type"]
        assert 0.0 < result.confidence <= 1.0
    else:
        assert result == no_challenge()


def test_every_provider_module_has_positive_and_negative_fixture():
    modules = {m.name for m in pkgutil.iter_modules(providers_pkg.__path__)} - NON_PROVIDER_MODULES
    assert len(modules) == 15
    for module in modules:
        provider_key = module
        cases = [c for c in CASES if c["provider"] == provider_key]
        assert any(c["expect"]["detected"] for c in cases), f"{module}: no positive fixture"
        assert any(not c["expect"]["detected"] for c in cases), f"{module}: no negative fixture"


def test_plain_200_page_is_not_a_challenge():
    plain = [c for c in CASES if c["provider"] == "plain"]
    assert plain
    for case in plain:
        assert not detect_from_response(case["status"], case["headers"], case["body"]).detected


def test_headers_only_response_is_checked():
    result = detect_from_response(403, {"x-datadome": "protected"}, "")
    assert result.detected and result.provider == "datadome"


def test_rate_limit_without_body():
    result = detect_from_response(429, {"retry-after": "30"}, "")
    assert result.detected and result.challenge_type.value == "rate_limit"


def test_legacy_positional_form_and_body_keyword():
    html = "<script src='https://ct.captcha-delivery.com/c.js'></script>"
    assert detect_from_response(html, 403, {}).provider == "datadome"
    assert detect_from_response(status_code=403, headers={}, body=html).provider == "datadome"


def test_offline_path_does_not_import_http_client_or_alterlab_internals():
    import subprocess
    import sys

    code = (
        "import sys; sys.path.insert(0, %r); "
        "from detect_vendor import detect_from_response; "
        "detect_from_response(200, {}, '<html></html>'); "
        "bad = [m for m in sys.modules if m == 'httpx' or m == 'shared' or m.startswith('shared.')]; "
        "sys.exit(1 if bad else 0)"
    ) % str(Path(__file__).resolve().parents[1] / "src")
    assert subprocess.run([sys.executable, "-I", "-c", code]).returncode == 0
