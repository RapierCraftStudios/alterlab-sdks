"""CLI --max-cost/--estimate/cost line against real API payload shapes (#42585)."""

import io
import json

import pytest

from alterlab import cli, cli_data

# Shapes follow services/api/app/schemas/scrape.py CostEstimate and the scrape response.
REAL_ESTIMATE = {
    "url": "https://example.com",
    "estimated_tier": "1",
    "estimated_credits": 300,
    "confidence": "high",
    "max_possible_credits": 4000,
    "reasoning": "static",
    "min_credits": 300,
    "likely_credits": 300,
    "max_credits": 4000,
    "drivers": [],
    "cost_usd": "0.000300",
}
REAL_SCRAPE = {
    "status_code": 200,
    "content": "# hi",
    "credits_used": 300,
    "cost_usd": "0.000300",
}


class RealShapeClient:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def estimate_cost(self, url, **kw):
        self.calls.append("estimate")
        return dict(REAL_ESTIMATE)

    def scrape(self, url, **kw):
        self.calls.append("scrape")
        return dict(REAL_SCRAPE)

    def batch_scrape(self, reqs, **kw):
        self.calls.append("batch")
        return {"jobs": [{"url": r["url"]} for r in reqs]}


@pytest.fixture
def real(monkeypatch):
    c = RealShapeClient()
    monkeypatch.setenv("ALTERLAB_API_KEY", "sk_test_fake")
    monkeypatch.setattr(cli_data, "client_from_env", lambda: c)
    return c


def test_max_cost_enforced_on_real_estimate_shape(real, capsys):
    assert cli.main(["scrape", "https://example.com", "--max-cost", "0.05"]) == 0
    assert "scrape" in real.calls
    real.calls.clear()
    # likely cost ($0.0003) is under the cap, worst case ($0.004) is not
    assert cli.main(["scrape", "https://example.com", "--max-cost", "0.001"]) == 1
    assert "exceeds --max-cost" in capsys.readouterr().err
    assert "scrape" not in real.calls


def test_estimate_prints_real_figure(real, capsys):
    assert cli.main(["scrape", "https://example.com", "--estimate"]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out)["estimated_credits"] == 300
    assert "unknown" not in out.err
    assert "estimated $0.0003" in out.err


def test_post_scrape_cost_equals_credits_used(real, capsys):
    assert cli.main(["scrape", "https://example.com"]) == 0
    assert "cost $0.0003" in capsys.readouterr().err


def test_usd_parses_string_and_number_cost():
    assert cli_data._usd({"cost_usd": "0.000300"}) == pytest.approx(0.0003)
    assert cli_data._usd({"cost_usd": 0.5}) == pytest.approx(0.5)
    assert cli_data._usd({"credits_used": 1500000}) == pytest.approx(1.5)


def test_batch_max_cost_uses_worst_case_scaled(real, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("https://a.co\nhttps://b.co\n"))
    # 2 urls * $0.004 worst case = $0.008
    assert cli.main(["batch", "--max-cost", "0.005"]) == 1
    assert "batch" not in real.calls
    monkeypatch.setattr("sys.stdin", io.StringIO("https://a.co\nhttps://b.co\n"))
    assert cli.main(["batch", "--max-cost", "0.01"]) == 0
