"""The host check: its arithmetic, its limits, and the criterion it is measuring against.

The point of these tests is that the *decision* to execute — or not — rests on this arithmetic, and an
arithmetic that silently rounds in the optimistic direction is how a 2 GB machine gets a checkpoint
downloaded onto it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "experiments" / "laya") not in sys.path:
    sys.path.insert(0, str(ROOT / "experiments" / "laya"))

import verify_host  # noqa: E402

SPECS = [
    {"alias": "english", "config": "c", "repo": "convaiinnovations/laya", "subfolder": None,
     "revision": "55cf4c4e" + "b" * 32, "weights_mb": 1700},
    {"alias": "multilingual", "config": "c", "repo": "convaiinnovations/laya",
     "subfolder": "multilingual", "revision": "55cf4c4e" + "b" * 32, "weights_mb": 1300},
]


def host(available_mb: int, *, total_mb: int | None = None, swap_mb: int = 0,
         avx2: bool = True, cgroup_limit_mb: int | None = None,
         cgroup_used_mb: int = 0) -> dict:
    return {
        "memory": {"mem_total_mb": total_mb if total_mb is not None else available_mb + 500,
                   "mem_available_mb": available_mb, "swap_mb": swap_mb},
        "mem_available_mb": available_mb,
        "cgroup": {"version": 2, "limit_mb": cgroup_limit_mb, "used_mb": cgroup_used_mb,
                   "free_mb": (cgroup_limit_mb - cgroup_used_mb) if cgroup_limit_mb else None},
        "effective_available_mb": available_mb,
        "cpu": {"count": 4, "avx2": avx2},
        "disk": {"root": {"free_mb": 20_000}},
    }


# --------------------------------------------------------------------------- arithmetic
def test_a_roomy_host_is_go_for_everything():
    results = verify_host.evaluate_host(host(8000), SPECS)
    assert [result.verdict for result in results] == ["GO", "GO"]


def test_the_needed_figure_is_runtime_plus_fp32_weights():
    english = verify_host.evaluate_host(host(8000), SPECS)[0]
    assert english.needed_mb == verify_host.BASE_RUNTIME_MB + 1700 == 1960
    multilingual = verify_host.evaluate_host(host(8000), SPECS)[1]
    assert multilingual.needed_mb == 1560


def test_a_host_that_fits_without_headroom_is_tight_not_go():
    """1 960 MB needed, 2 200 MB free: it fits, and it is not comfortable."""
    english = verify_host.evaluate_host(host(2200), SPECS)[0]
    assert english.verdict == "TIGHT"
    assert any("headroom" in reason for reason in english.reasons)


def test_a_host_below_the_need_is_no_go_and_says_by_how_much():
    english = verify_host.evaluate_host(host(1456), SPECS)[0]
    assert english.verdict == "NO-GO"
    assert any("short by 504 MB" in reason for reason in english.reasons)


def test_this_preparation_machines_numbers_are_no_go_for_every_candidate():
    """The measurement this phase actually took: 1 456 MB usable, no swap, 1 982 MB total."""
    results = verify_host.evaluate_host(host(1456, total_mb=1982), SPECS)
    assert all(result.verdict == "NO-GO" for result in results)
    assert all(any("no swap" in reason for reason in result.reasons) for result in results)


def test_the_reserve_for_other_processes_is_added_to_the_need():
    reserved = verify_host.evaluate_host(host(3000), SPECS, reserve_mb=950)[0]
    assert reserved.needed_mb == 1960 + 950
    assert reserved.verdict == "TIGHT", "2 910 needed of 3 000 free: it fits, and that is all"
    short = verify_host.evaluate_host(host(2000), SPECS, reserve_mb=950)[0]
    assert short.verdict == "NO-GO"


def test_a_machine_without_avx2_is_refused_whatever_the_ram():
    results = verify_host.evaluate_host(host(64000, avx2=False), SPECS)
    assert [result.verdict for result in results] == ["NO-GO", "NO-GO"]
    assert any("AVX2" in reason for reason in results[0].reasons)


def test_the_cgroup_ceiling_is_named_when_it_is_what_binds():
    roomy = host(6000)
    roomy["effective_available_mb"] = 1200          # the caller already took min() with the cgroup
    roomy["cgroup"] = {"version": 2, "limit_mb": 1854, "used_mb": 654, "free_mb": 1200}
    result = verify_host.evaluate_host(roomy, SPECS)[0]
    assert result.verdict == "NO-GO"
    assert any("cgroup" in reason for reason in result.reasons)


# --------------------------------------------------------------------------- the criterion
def test_the_policy_check_applies_the_briefs_4_gb_and_8_gb():
    below = verify_host.print_policy(host(1456, total_mb=1982))
    assert below["passes"] is False and below["preferred"] is False
    minimum = verify_host.print_policy(host(4096, total_mb=8192))
    assert minimum["passes"] is True and minimum["preferred"] is False
    preferred = verify_host.print_policy(host(8192, total_mb=16384))
    assert preferred["passes"] is True and preferred["preferred"] is True


def test_a_host_whose_total_ram_is_below_the_requirement_cannot_be_idled_into_qualifying(capsys):
    verify_host.print_policy(host(1456, total_mb=1982))
    output = capsys.readouterr().out
    assert "total RAM is below the requirement" in output


def test_a_small_host_with_a_bigger_total_is_told_it_may_be_freed(capsys):
    """A 32 GB machine using most of its RAM is a different answer from a 2 GB machine."""
    verify_host.print_policy(host(1456, total_mb=32768))
    assert "freeing this host may qualify it" in capsys.readouterr().out


# --------------------------------------------------------------------------- parsers
def test_meminfo_is_read_in_megabytes(tmp_path):
    path = tmp_path / "meminfo"
    path.write_text("MemTotal:        2030416 kB\nMemAvailable:    1487696 kB\nSwapTotal:       0 kB\n")
    values = verify_host.read_meminfo(path)
    assert values["memtotal"] == 1982
    assert values["memavailable"] == 1452
    assert values["swaptotal"] == 0


def test_a_cgroup_limit_is_read_and_unlimited_is_none(tmp_path):
    group = tmp_path / "user"
    group.mkdir()
    (group / "memory.max").write_text("1944928256\n")
    (group / "memory.current").write_text("338509824\n")
    (group / "memory.swap.max").write_text("max\n")
    assert verify_host._as_mb(group / "memory.max") == 1854
    assert verify_host._as_mb(group / "memory.current") == 322
    assert verify_host._as_mb(group / "memory.swap.max") is None


def test_cached_checkpoints_recognises_a_snapshot_and_nothing_else(tmp_path, monkeypatch):
    hub = tmp_path / "hub"
    snapshot = hub / "models--convaiinnovations--laya" / "snapshots" / "abc123"
    (snapshot / "multilingual").mkdir(parents=True)
    (snapshot / "multilingual" / "model.safetensors").write_bytes(b"x")
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    found = verify_host.cached_checkpoints({"english": None, "multilingual": "multilingual"})
    assert found == {"english": False, "multilingual": True}


def test_the_committed_candidate_configs_are_what_the_check_reads():
    """The check must not carry its own copy of the memory figures."""
    for alias in verify_host.CANDIDATES:
        spec = verify_host.load_candidate(alias)
        document = json.loads(
            (verify_host.CONFIGS / f"laya_{alias.replace('-', '_')}.json").read_text(encoding='utf-8'))
        assert spec["revision"] == document["expected_revision"]
        assert spec["weights_mb"] == document["service"]["resident_fp32_mb"]
        assert spec["repo"] == document["service"]["served_from"]["repo"]
