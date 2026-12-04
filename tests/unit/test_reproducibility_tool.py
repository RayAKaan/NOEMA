"""Tests for the Phase 1.0 reproduction checker.

The checker exists to make a claim honest: "results reproduce" must not be satisfiable by
"the JSON files are byte-identical because both runs were idle". These tests pin the
distinction in both directions - a timing difference is not a failure, a token difference is.
"""
from __future__ import annotations

import json
from pathlib import Path

from experiments.check_reproducibility import compare, is_provenance, is_volatile


def _write(directory: Path, name: str, payload: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(json.dumps(payload))


def test_timing_and_memory_and_ids_are_volatile():
    assert is_volatile("engine_run_ms", 807.68)
    assert is_volatile("decode_ms_per_token", 67.19)
    assert is_volatile("prefill_ms", 348.8)
    assert is_volatile("peak_rss_mb", 1027.7)
    assert is_volatile("reality_id", "r_1795260697277722dad2f1c")
    assert is_volatile("a", "ckpt_5769ec90d26900476fc0079e")
    assert is_volatile("elapsed_seconds", 18.65)


def test_results_are_not_volatile():
    # These are the things a reproduction claim is actually about.
    for key in ("size_bytes", "tokens", "generated_ids", "config_hash", "resume_from",
                "tokens_to_rebuild", "reusable_tokens", "kind", "relation"):
        assert not is_volatile(key, 123), key


def test_a_timing_only_difference_is_reproducible(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    base = {"tokens": [1, 2, 3], "engine_run_ms": 800.0,
            "reality": {"reality_id": "r_aaaaaaaaaaaa", "text": "hello"}}
    other = {"tokens": [1, 2, 3], "engine_run_ms": 650.0,
             "reality": {"reality_id": "r_bbbbbbbbbbbb", "text": "hello"}}
    _write(a, "A.json", base)
    _write(b, "A.json", other)

    report = compare(a, b)
    assert report["ok"] is True
    assert report["substantive"] == []
    assert report["artefacts"]["A.json"]["status"] == "volatile-only"


def test_a_token_difference_is_not_reproducible(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _write(a, "A.json", {"tokens": [1, 2, 3], "engine_run_ms": 800.0})
    _write(b, "A.json", {"tokens": [1, 2, 4], "engine_run_ms": 800.0})

    report = compare(a, b)
    assert report["ok"] is False
    # The path is the exact index that differs (`tokens[2]`), not just the field name: a
    # report that says "tokens differ" makes someone diff 12 integers by hand.
    assert any(d["path"] == "tokens[2]" for d in report["substantive"])


def test_a_cache_size_difference_is_not_reproducible(tmp_path):
    """A serialised KV cache size is a function of geometry, not of how long the run took."""
    a, b = tmp_path / "a", tmp_path / "b"
    _write(a, "E.json", {"persisted": {"size_bytes": 818316}})
    _write(b, "E.json", {"persisted": {"size_bytes": 744588}})

    report = compare(a, b)
    assert report["ok"] is False
    assert any("size_bytes" in d["path"] for d in report["substantive"])


def test_a_differing_commit_is_provenance_not_failure(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _write(a, "M.json", {"hardware": {"git": {"head": "aaa", "dirty": False}},
                         "tokens": [1]})
    _write(b, "M.json", {"hardware": {"git": {"head": "bbb", "dirty": False}},
                         "tokens": [1]})

    assert is_provenance("hardware.git.head")
    report = compare(a, b)
    assert report["ok"] is True
    assert len(report["provenance"]) == 1
    assert report["substantive"] == []


def test_a_missing_artefact_is_substantive(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _write(a, "A.json", {"tokens": [1]})
    _write(a, "B.json", {"tokens": [2]})
    _write(b, "A.json", {"tokens": [1]})

    report = compare(a, b)
    assert report["ok"] is False
    assert report["artefacts"]["B.json"]["status"] == "missing"


def test_length_changes_are_reported_rather_than_zipped_away(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _write(a, "A.json", {"tokens": [1, 2, 3]})
    _write(b, "A.json", {"tokens": [1, 2]})

    report = compare(a, b)
    assert report["ok"] is False
    assert "length" in report["substantive"][0]["detail"]
