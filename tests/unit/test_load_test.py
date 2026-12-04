"""DW-19 — the load harness's own accounting, tested without a server.

The point of testing this is not ceremony: a percentile function that is subtly wrong turns a
p99 of 40 ms into a p99 of 4 ms, and the number is what the whole exercise produces. The
`run_load` path is exercised with an injected client, which is honest: it proves the harness
counts correctly, not that the API survives load.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import load_test  # noqa: E402


def test_percentiles_are_nearest_rank_and_reproducible():
    values = [10, 20, 30, 40, 50]
    assert load_test.percentile(values, 0.0) == 10
    assert load_test.percentile(values, 0.5) == 30
    assert load_test.percentile(values, 1.0) == 50
    assert load_test.percentile([], 0.9) == 0.0


def test_an_out_of_range_fraction_is_refused():
    with pytest.raises(ValueError):
        load_test.percentile([1.0], 1.5)


def test_the_summary_reports_errors_separately_from_successes():
    summary = load_test.summarise([10.0, 20.0, 30.0], {"HTTP_503": 1}, elapsed_s=3.0)
    assert summary["ok"] == 3
    assert summary["requests"] == 4
    assert summary["error_rate"] == 0.25
    assert summary["throughput_per_s"] == 1.0
    assert summary["p50_ms"] == 20.0


def test_the_summary_says_it_is_not_a_model_benchmark():
    assert "not a model benchmark" in load_test.summarise([1.0], {}, 1.0)["note"]
    assert "not the model" in load_test.plan_load("http://x", 1, 1, 1).as_dict()["warning"]


def test_a_plan_refuses_impossible_settings():
    with pytest.raises(ValueError):
        load_test.plan_load("http://x", 0, 1, 1)
    with pytest.raises(ValueError):
        load_test.plan_load("http://x", 1, 0, 1)
    with pytest.raises(ValueError):
        load_test.plan_load("ftp://x", 1, 1, 1)


def test_the_plan_normalises_the_url():
    assert load_test.plan_load("http://127.0.0.1:8001/", 2, 5, 4).url == "http://127.0.0.1:8001"


def test_run_load_counts_successes_and_failures_with_an_injected_client():
    plan = load_test.plan_load("http://x", 2, 6, 4)
    calls = {"n": 0}

    def flaky(plan, prompt):
        calls["n"] += 1
        if calls["n"] % 3 == 0:
            raise RuntimeError("boom")
        return 200, {}

    result = load_test.run_load(plan, client=flaky)
    assert result.count == 4
    assert result.errors == {"RuntimeError": 2}
    summary = result.summarise()
    assert summary["requests"] == 6 and summary["ok"] == 4


def test_plan_mode_touches_no_network(capsys):
    assert load_test.main(["--plan"]) == 0
    import json

    payload = json.loads(capsys.readouterr().out)
    assert payload["concurrency"] == 4


def test_an_unreachable_server_is_an_explicit_exit_not_a_traceback(capsys):
    code = load_test.main(["--url", "http://127.0.0.1:9", "--requests", "1"])
    assert code == load_test.EXIT_NO_SERVER
    assert "DW-01" in capsys.readouterr().err
