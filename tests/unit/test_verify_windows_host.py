"""The host-qualification policy, tested without a host (Phase 1.7, task A3).

`experiments/real_model/verify_windows_host.py` decides whether a machine may load a model. Its
probes cannot run in CI — they need Windows, an NVIDIA driver, or both — but its *policy* is a pure
function over a dict, and that is what these tests pin.

The distinction matters: if the verdict logic is only ever exercised by the machine that is being
judged, then a bug in it is indistinguishable from a property of that machine. Every branch below is
a synthetic host, so a boundary that moves fails here first.
"""
from __future__ import annotations

import json

import pytest

from experiments.real_model import verify_windows_host as host_check


def host(*, available_gib: float | None = 16.0, total_gib: float = 16.0, known: bool = True,
         vram_free_mib: int | None = None, torch: bool = True, cuda: bool = True,
         weights: bool = False, weights_mb: float = 548.0,
         available_page_file: int | None = 4 * host_check.GIB) -> dict:
    """A synthetic host record with every knob the policy reads."""
    gpu: dict = {"present": False, "reason": "no driver"}
    if vram_free_mib is not None:
        gpu = {"present": True, "name": "NVIDIA GeForce GTX 1650",
               "vram_total_mib": 4096, "vram_used_mib": 4096 - vram_free_mib,
               "vram_free_mib": vram_free_mib, "driver_version": "560.94",
               "compute_capability": "7.5"}
    return {
        "tool": "test",
        "tool_version": "test",
        "generated_at": "2026-11-18T09:30:00+00:00",
        "platform": {"system": "Windows", "release": "10", "version": "10.0.22631",
                     "machine": "AMD64", "python": "3.13.0", "is_windows": True,
                     "windows_build": "Windows 11 Pro 23H2 (build 22631)"},
        "cpu": {"model": "AMD64", "logical_cpus": 8, "machine": "AMD64"},
        "memory": {
            "known": known,
            "total": int(total_gib * host_check.GIB) if total_gib else None,
            "available": int(available_gib * host_check.GIB) if available_gib is not None else None,
            "total_page_file": 20 * host_check.GIB,
            "available_page_file": available_page_file,
            "source": "GlobalMemoryStatusEx",
        },
        "gpu": gpu,
        "python": {"version": "3.13.0", "in_virtualenv": True, "prefix": "C:/venv",
                   "executable": "C:/venv/python.exe", "implementation": "CPython"},
        "torch": {"present": torch, "version": "2.15.0+cu121" if torch else None,
                  "cuda_build": "12.1" if torch else None,
                  "cuda_available": cuda if torch else None,
                  "device_name": "GTX 1650" if (torch and cuda) else None},
        "transformers": {"present": torch, "version": "5.24.1" if torch else None},
        "hf_cache": ({"present": True, "model": "gpt2", "cache_root": "C:/cache",
                      "cache_dir": "C:/cache/models--gpt2",
                      "bytes": int(weights_mb * host_check.MIB),
                      "weight_files": ["model.safetensors"], "snapshots": ["abc"]}
                     if weights else
                     {"present": False, "model": "gpt2", "cache_root": None,
                      "searched": ["C:/Users/x/.cache/huggingface/hub"]}),
        "disk": {"path": "C:/noema", "total": 500 * host_check.GIB, "free": 120 * host_check.GIB,
                 "used": 380 * host_check.GIB},
    }


# ------------------------------------------------------------------ the four memory bands
@pytest.mark.parametrize("available_gib, band", [
    (0.94, "fail"),
    (3.99, "fail"),
    (4.0, "restricted"),
    (5.5, "restricted"),
    (6.0, "conditional"),
    (7.99, "conditional"),
    (8.0, "preferred"),
    (15.4, "preferred"),
])
def test_every_band_boundary_is_pinned(available_gib: float, band: str) -> None:
    assert host_check.evaluate(host(available_gib=available_gib))["band"] == band


def test_below_four_gib_is_a_fail_and_names_the_shortfall() -> None:
    verdict = host_check.evaluate(host(available_gib=2.5))
    assert verdict["verdict"] == "FAIL"
    assert verdict["available_gib"] == 2.5
    assert any("4 GiB floor" in reason for reason in verdict["reasons"])
    assert any("resident weights" in reason for reason in verdict["reasons"])


def test_four_to_six_gib_is_conditional_not_a_pass() -> None:
    verdict = host_check.evaluate(host(available_gib=5.0))
    assert verdict["verdict"] == "CONDITIONAL"
    assert any("not GPT-2 concurrently" in reason for reason in verdict["reasons"])


def test_eight_gib_or_more_passes() -> None:
    assert host_check.evaluate(host(available_gib=15.4))["verdict"] == "PASS"


def test_installed_ram_is_never_substituted_for_available_ram() -> None:
    """A 16 GB machine with 3 GiB free is a FAIL. The specification sheet is not the measurement."""
    verdict = host_check.evaluate(host(available_gib=3.0, total_gib=16.0))
    assert verdict["verdict"] == "FAIL"


# ------------------------------------------------------------------ unmeasurable platforms
def test_unmeasured_memory_is_conditional_never_a_fail_or_a_pass() -> None:
    verdict = host_check.evaluate(host(available_gib=None, known=False))
    assert verdict["verdict"] == "CONDITIONAL"
    assert verdict["available_gib"] is None
    assert any("could not be measured" in reason for reason in verdict["reasons"])


# ------------------------------------------------------------------ GPU reporting
def test_absent_gpu_is_a_warning_and_cpu_remains_valid() -> None:
    verdict = host_check.evaluate(host(available_gib=15.4, vram_free_mib=None))
    assert verdict["verdict"] == "PASS"
    assert any("no NVIDIA GPU" in warning for warning in verdict["warnings"])
    assert any("CPU execution remains valid" in warning for warning in verdict["warnings"])


def test_a_gtx_1650_is_reported_as_enough_for_this_model() -> None:
    verdict = host_check.evaluate(host(available_gib=15.4, vram_free_mib=3500))
    assert not any("below the" in warning for warning in verdict["warnings"])
    assert any("comfortable for a 124M-parameter" in warning for warning in verdict["warnings"])


def test_a_nearly_full_card_is_flagged_rather_than_assumed_sufficient() -> None:
    verdict = host_check.evaluate(host(available_gib=15.4, vram_free_mib=800))
    assert any("below the 2048 MiB" in warning for warning in verdict["warnings"])


# ------------------------------------------------------------------ dependencies and weights
def test_missing_torch_and_transformers_become_install_approvals() -> None:
    verdict = host_check.evaluate(host(available_gib=15.4, torch=False))
    approvals = " ".join(verdict["approvals_required"])
    assert "G-2" in approvals

    assert "torch" in approvals
    assert "transformers" in approvals
    assert verdict["verdict"] == "PASS", "a missing dependency is a gate, not a host failure"


def test_cpu_only_torch_is_measured_not_assumed() -> None:
    verdict = host_check.evaluate(host(available_gib=15.4, torch=True, cuda=False))
    assert any("CUDA is not available" in warning for warning in verdict["warnings"])


def test_absent_weights_become_a_download_approval_with_a_size() -> None:
    verdict = host_check.evaluate(host(available_gib=15.4, weights=False))
    approvals = " ".join(verdict["approvals_required"])
    assert "G-1" in approvals
    assert f"{host_check.CANDIDATE_WEIGHT_MB} MB" in approvals
    assert verdict["download_estimate_mb"] > host_check.CANDIDATE_WEIGHT_MB


def test_present_weights_remove_the_download_approval() -> None:
    verdict = host_check.evaluate(host(available_gib=15.4, weights=True))
    assert not any("G-1" in approval for approval in verdict["approvals_required"])
    assert any("already cached" in warning for warning in verdict["warnings"])


# ------------------------------------------------------------------ page file
def test_an_exhausted_page_file_is_a_warning_not_a_fail() -> None:
    verdict = host_check.evaluate(host(available_gib=15.4, available_page_file=0))
    assert verdict["verdict"] == "PASS"
    assert any("OOM killer" in warning for warning in verdict["warnings"])


# ------------------------------------------------------------------ the tool's own contract
def test_json_record_round_trips_and_carries_the_verdict(tmp_path) -> None:
    record = host(available_gib=15.4)
    record["verdict"] = host_check.evaluate(record)
    path = tmp_path / "host_report.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True))
    loaded = json.loads(path.read_text(encoding='utf-8'))
    assert loaded["verdict"]["verdict"] == "PASS"
    assert loaded["memory"]["available"] == record["memory"]["available"]


def test_the_report_is_serialisable_with_unknown_probes() -> None:
    """A probe that could not measure must still serialise; a missing GPU must not break the file."""
    record = host(available_gib=None, known=False)
    record["gpu"] = host_check._unknown("nvidia-smi absent")
    record["verdict"] = host_check.evaluate(record)
    text = json.dumps(record, sort_keys=True)
    assert '"known": false' in text


def test_reserve_can_move_a_verdict_across_a_band_boundary() -> None:
    """9 GiB free passes; 9 GiB free with 2 GiB reserved for the OS is 7 GiB, which does not.

    This is the knob that exists because "16 GB installed" and "what is actually there while the
    editor, the browser and Windows are running" are different numbers.
    """
    spare = host(available_gib=9.0)
    assert host_check.evaluate(spare)["verdict"] == "PASS"

    reserved = host(available_gib=9.0)
    reserved["memory"]["usable_available"] = reserved["memory"]["available"] - 2 * host_check.GIB
    reserved["memory"]["reserve_mb"] = 2048
    verdict = host_check.evaluate(reserved)
    assert verdict["available_gib"] == 7.0
    assert verdict["verdict"] == "CONDITIONAL"


def test_a_negative_reserve_is_a_usage_error(capsys) -> None:
    with pytest.raises(SystemExit) as caught:
        host_check.main(["--reserve-mb", "-1"])
    assert caught.value.code == 2
    assert "--reserve-mb" in capsys.readouterr().err


def test_fail_exits_with_three(tmp_path, monkeypatch, capsys) -> None:
    """Exit code 3 is the script's contract with a caller; Phase 1.5's tool uses the same one."""
    monkeypatch.setattr(host_check, "collect", lambda reserve_mb=0: host(available_gib=2.0))
    code = host_check.main(["--json", str(tmp_path / "r.json")])
    assert code == 3
    assert "FAIL" in capsys.readouterr().out
    assert json.loads((tmp_path / "r.json").read_text(encoding='utf-8'))["verdict"]["verdict"] == "FAIL"


def test_conditional_and_pass_exit_with_zero(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(host_check, "collect", lambda reserve_mb=0: host(available_gib=5.0))
    assert host_check.main(["--json", str(tmp_path / "r.json")]) == 0
    monkeypatch.setattr(host_check, "collect", lambda reserve_mb=0: host(available_gib=15.4))
    assert host_check.main(["--json", str(tmp_path / "r.json")]) == 0
