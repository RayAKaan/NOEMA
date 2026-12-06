"""Real-model host qualification for NOEMA — read-only (Phase 1.7, task A1+A2).

Answers one question with measurements instead of specifications: **can this machine execute
NOEMA's real adapter, and if not, why not?** It is the Windows counterpart of
`experiments/laya/verify_host.py`, and it keeps that tool's conventions on purpose — a
`PASS` / `CONDITIONAL` / `FAIL` verdict, a `--json` record written for the approval trail, and an
exit code that a script can branch on.

What it does *not* do, by construction:

* **no downloads** — the Hugging Face cache is inspected, never populated (`HFHooksAdapter.load`
  is `local_files_only=True`, so nothing downstream could download even if this probe wanted to);
* **no installs** — a missing `torch` is reported as missing, with the gate that would fix it;
* **no system changes** — it reads. Drivers, page files and the system interpreter are never touched;
* **no capability it did not test** — every probe that cannot run returns `"unknown"` and says so,
  rather than defaulting to something that reads like a pass.

Usage:

    python experiments/real_model/verify_windows_host.py
    python experiments/real_model/verify_windows_host.py --json host_report.json
    python experiments/real_model/verify_windows_host.py --json host_report.json --reserve-mb 2048

Exit codes: `0` PASS or CONDITIONAL · `3` FAIL (the shortfall is printed) · `2` usage error.

The memory bands are the ones Phase 1.7 defined, applied to **available** physical RAM at the moment
of measurement — not to installed RAM, which is what a specification sheet states:

    < 4 GiB   FAIL       no model is loaded
    4-6 GiB   RESTRICTED single model only; no concurrent GPT-2 + NOEMA
    6-8 GiB   CONDITIONAL one measured experiment at a time
    >= 8 GiB  PREFERRED  controlled experiments
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

TOOL = "experiments/real_model/verify_windows_host.py"
TOOL_VERSION = "1.0.0"

GIB = 1024 ** 3
MIB = 1024 ** 2

#: The model this phase's evidence run uses. `tests/real/` and `api/app.py` both default to it.
CANDIDATE_MODEL = "gpt2"
#: Published sizes for `gpt2` (124M params): the safetensors weight file plus config/tokenizer.
#: Recorded so the report can say how much disk the weights need *before* anything is fetched;
#: the cache probe replaces these with measured bytes once the files are present.
CANDIDATE_WEIGHT_MB = 548
CANDIDATE_EXTRA_MB = 2

#: fp32 GPT-2 (124M) resident weights, from docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md, plus the
#: ~250 MB interpreter + torch + transformers runtime measured for the LAYA work on this class of
#: machine. Used for the *arithmetic in the report*, never as a substitute for the measurement.
MODEL_RESIDENT_MB = 500
RUNTIME_RESIDENT_MB = 250

#: (upper bound in GiB, band name, status, verdict-bearing note) — ascending.
MEMORY_BANDS: tuple[tuple[float, str, str, str], ...] = (
    (4.0, "fail", "FAIL",
     "below the 4 GiB floor: no model is loaded on this host"),
    (6.0, "restricted", "CONDITIONAL",
     "4-6 GiB: one model at a time, and not GPT-2 concurrently with the NOEMA backend"),
    (8.0, "conditional", "CONDITIONAL",
     "6-8 GiB: a single measured experiment at a time, with the numbers recorded"),
    (float("inf"), "preferred", "PASS",
     "8 GiB or more: preferred for controlled experiments"),
)

#: VRAM below this is not enough for a 500 MB fp32 model plus the CUDA context and KV cache.
MIN_USEFUL_VRAM_MIB = 2048


# --------------------------------------------------------------------------- probes
def _unknown(reason: str) -> dict[str, Any]:
    """A probe that could not measure says so. It never silently looks like a success."""
    return {"known": False, "reason": reason}


def probe_platform() -> dict[str, Any]:
    info: dict[str, Any] = {
        "system": platform.system() or "unknown",
        "release": platform.release() or "unknown",
        "version": platform.version() or "unknown",
        "machine": platform.machine() or "unknown",
        "python": platform.python_version(),
        "is_windows": sys.platform.startswith("win"),
    }
    if sys.platform.startswith("win"):
        info["windows_build"] = _windows_build()
    return info


def _windows_build() -> str | None:
    """The real Windows build number (`10.0.22631`), which `platform.version()` also carries."""
    try:
        import winreg  # Windows-only; imported where it can exist

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            product = winreg.QueryValueEx(key, "ProductName")[0]
            build = winreg.QueryValueEx(key, "CurrentBuildNumber")[0]
            display = winreg.QueryValueEx(key, "DisplayVersion")[0]
        return f"{product} {display} (build {build})"
    except Exception:  # noqa: BLE001 - any failure here is "unknown", not a crash
        return None


def probe_cpu() -> dict[str, Any]:
    return {
        "model": platform.processor() or "unknown",
        "logical_cpus": os.cpu_count(),
        "machine": platform.machine() or "unknown",
    }


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def probe_memory() -> dict[str, Any]:
    """Physical and commit memory in bytes. `GlobalMemoryStatusEx` is the Windows source."""
    if sys.platform.startswith("win"):
        return _memory_windows()
    if sys.platform == "darwin":
        return _memory_darwin()
    return _memory_linux()


def _memory_windows() -> dict[str, Any]:
    try:
        status = _MemoryStatusEx()
        status.dwLength = ctypes.sizeof(_MemoryStatusEx)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
            return {**_unknown("GlobalMemoryStatusEx returned false"), "total_page_file": None}
        return {
            "known": True,
            # "Page file" totals here are the *commit limit*: RAM plus whatever the page file can
            # back. Reported separately and never added to physical RAM when judging headroom,
            # because a 16 GB machine with a 4 GB page file is still a 16 GB machine.
            "total": int(status.ullTotalPhys),
            "available": int(status.ullAvailPhys),
            "total_page_file": int(status.ullTotalPageFile),
            "available_page_file": int(status.ullAvailPageFile),
            "memory_load_percent": int(status.dwMemoryLoad),
            "source": "GlobalMemoryStatusEx",
        }
    except Exception as exc:  # noqa: BLE001 - probing must never raise
        return {**_unknown(f"memory probe failed: {exc}"), "total_page_file": None}


def _memory_linux() -> dict[str, Any]:
    try:
        values: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding='utf-8').splitlines():
            key, _, rest = line.partition(":")
            if key in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree", "CommitLimit"}:
                values[key] = int(rest.strip().split()[0]) * 1024
        return {
            "known": "MemTotal" in values and "MemAvailable" in values,
            "total": values.get("MemTotal"),
            "available": values.get("MemAvailable"),
            "total_page_file": values.get("CommitLimit"),
            "available_page_file": None,
            "swap_total": values.get("SwapTotal"),
            "swap_free": values.get("SwapFree"),
            "source": "/proc/meminfo",
        }
    except Exception as exc:  # noqa: BLE001
        return {**_unknown(f"memory probe failed: {exc}"), "total_page_file": None}


def _memory_darwin() -> dict[str, Any]:
    try:
        total = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True,
                                   text=True, check=False, timeout=10).stdout.strip())
        free = _darwin_free_bytes()
        return {"known": free is not None, "total": total, "available": free,
                "total_page_file": None, "available_page_file": None, "source": "sysctl + vm_stat"}
    except Exception as exc:  # noqa: BLE001
        return {**_unknown(f"memory probe failed: {exc}"), "total_page_file": None}


def _darwin_free_bytes() -> int | None:
    try:
        out = subprocess.run(["vm_stat"], capture_output=True, text=True, check=False,
                             timeout=10).stdout
        page_size = 4096
        free_pages = inactive = 0
        for line in out.splitlines():
            if "page size of" in line:
                page_size = int(line.split("page size of")[1].split()[0])
            if line.startswith("Pages free:"):
                free_pages = int(line.split(":")[1].strip().rstrip("."))
            elif line.startswith("Pages inactive:"):
                inactive = int(line.split(":")[1].strip().rstrip("."))
        return (free_pages + inactive) * page_size
    except Exception:  # noqa: BLE001
        return None


def probe_gpu() -> dict[str, Any]:
    """Whatever `nvidia-smi` reports, or a stated absence. It ships with the driver, not with CUDA."""
    executable = shutil.which("nvidia-smi")
    if not executable:
        return {"present": False, "reason": "nvidia-smi not on PATH (no NVIDIA driver, or none "
                                            "installed)"}
    query = "name,memory.total,memory.used,driver_version,compute_cap"
    try:
        result = subprocess.run([executable, f"--query-gpu={query}", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, check=False, timeout=20)
    except Exception as exc:  # noqa: BLE001
        return {"present": False, "reason": f"nvidia-smi failed: {exc}"}
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        return {"present": False, "reason": f"nvidia-smi exited {result.returncode}: "
                                            f"{detail[0] if detail else 'no output'}"}
    line = (result.stdout.strip().splitlines() or [""])[0]
    fields = [part.strip() for part in line.split(",")]
    if len(fields) < 5:
        return {"present": False, "reason": f"unexpected nvidia-smi output: {line!r}"}
    try:
        total_mib = int(float(fields[1]))
        used_mib = int(float(fields[2]))
    except ValueError:
        return {"present": False, "reason": f"unparseable nvidia-smi memory fields: {line!r}"}
    return {
        "present": True,
        "name": fields[0],
        "vram_total_mib": total_mib,
        "vram_used_mib": used_mib,
        "vram_free_mib": total_mib - used_mib,
        "driver_version": fields[3],
        "compute_capability": fields[4],
    }


def probe_python_env() -> dict[str, Any]:
    return {
        "version": sys.version.split()[0],
        "executable": sys.executable,
        "prefix": sys.prefix,
        "in_virtualenv": sys.prefix != sys.base_prefix,
        "implementation": platform.python_implementation(),
    }


def probe_package(module: str) -> dict[str, Any]:
    """Whether a distribution is importable, its version, and — never — whether it is installed."""
    import importlib.util

    spec = importlib.util.find_spec(module)
    if spec is None:
        return {"present": False, "version": None}
    version = None
    try:
        from importlib.metadata import PackageNotFoundError
        from importlib.metadata import version as dist_version

        try:
            version = dist_version(module)
        except PackageNotFoundError:
            version = getattr(sys.modules.get(module), "__version__", None)
    except Exception:  # noqa: BLE001
        version = None
    return {"present": True, "version": version}


def probe_torch() -> dict[str, Any]:
    """Torch's own answers, imported only when it exists. No download, no CUDA init beyond a probe."""
    base = probe_package("torch")
    if not base["present"]:
        return {"present": False, "version": None, "cuda_build": None, "cuda_available": None,
                "device_name": None, "reason": "torch is not importable in this interpreter"}
    info: dict[str, Any] = {"present": True, "version": base["version"], "cuda_build": None,
                            "cuda_available": None, "device_name": None}
    try:
        import torch

        info["cuda_build"] = torch.version.cuda
        info["cuda_available"] = bool(torch.cuda.is_available())
        if info["cuda_available"]:
            info["device_name"] = torch.cuda.get_device_name(0)
            info["cuda_capability"] = ".".join(str(part) for part in torch.cuda.get_device_capability(0))
    except Exception as exc:  # noqa: BLE001 - a broken torch is a finding, not a crash
        info["reason"] = f"importing torch failed: {exc}"
    return info


def hf_cache_roots() -> list[Path]:
    """Every plausible Hugging Face cache root, most explicit first. None of them is created."""
    roots: list[Path] = []
    for variable in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        if os.environ.get(variable):
            roots.append(Path(os.environ[variable]))
    if os.environ.get("HF_HOME"):
        roots.append(Path(os.environ["HF_HOME"]) / "hub")
    default = Path.home() / ".cache" / "huggingface" / "hub"
    roots.append(default)
    if sys.platform.startswith("win") and os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "huggingface" / "hub")
    seen: list[Path] = []
    for root in roots:
        if root not in seen:
            seen.append(root)
    return seen


def probe_weights(model: str = CANDIDATE_MODEL) -> dict[str, Any]:
    """Is the model already in the cache? Measured bytes, and nothing that fetches anything."""
    folder = "models--" + model.replace("/", "--")
    for root in hf_cache_roots():
        candidate = root / folder
        if not candidate.is_dir():
            continue
        size = sum(path.stat().st_size for path in candidate.rglob("*") if path.is_file())
        weight_files = sorted(p.name for p in candidate.rglob("*")
                              if p.is_file() and p.suffix in {".safetensors", ".bin"})
        snapshots = list((candidate / "snapshots").glob("*")) if (candidate / "snapshots").is_dir() else []
        return {
            "present": bool(weight_files),
            "model": model,
            "cache_root": str(root),
            "cache_dir": str(candidate),
            "bytes": size,
            "weight_files": weight_files[:8],
            "snapshots": [path.name for path in snapshots][:4],
        }
    return {"present": False, "model": model, "cache_root": None,
            "searched": [str(root) for root in hf_cache_roots()]}


def probe_disk(path: Path | None = None) -> dict[str, Any]:
    target = path or Path.cwd()
    try:
        usage = shutil.disk_usage(str(target))
        return {"path": str(target), "total": usage.total, "free": usage.free,
                "used": usage.used}
    except Exception as exc:  # noqa: BLE001
        return {**_unknown(f"disk probe failed: {exc}")}


def collect(reserve_mb: int = 0) -> dict[str, Any]:
    """Every probe, in one record. `reserve_mb` is subtracted from available RAM before judging."""
    memory = probe_memory()
    available = memory.get("available")
    if isinstance(available, int):
        memory["usable_available"] = max(0, available - reserve_mb * MIB)
        memory["reserve_mb"] = reserve_mb
    return {
        "tool": TOOL,
        "tool_version": TOOL_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "platform": probe_platform(),
        "cpu": probe_cpu(),
        "memory": memory,
        "gpu": probe_gpu(),
        "python": probe_python_env(),
        "torch": probe_torch(),
        "transformers": probe_package("transformers"),
        "hf_cache": probe_weights(),
        "disk": probe_disk(),
    }


# --------------------------------------------------------------------------- policy (pure)
def band_for(gib: float) -> tuple[str, str, str]:
    """The brief's four bands, applied to available RAM in GiB."""
    for upper, band, status, note in MEMORY_BANDS:
        if gib < upper:
            return band, status, note
    raise AssertionError("unreachable: the last band is unbounded")


def evaluate(host: dict[str, Any], *, model: str = CANDIDATE_MODEL) -> dict[str, Any]:
    """Pure verdict over a collected (or synthetic) host record.

    Pure on purpose: every branch below is unit-tested in
    `tests/unit/test_verify_windows_host.py` with hand-written host dicts, so no test needs a
    GPU, Windows, torch, or 16 GB of RAM to exercise the policy that will decide the run.
    """
    reasons: list[str] = []
    warnings: list[str] = []
    approvals: list[str] = []

    memory = host.get("memory") or {}
    available = memory.get("usable_available", memory.get("available"))
    if not memory.get("known", False) or not isinstance(available, int):
        status = "CONDITIONAL"
        band = "unmeasured"
        gib = None
        reasons.append("available memory could not be measured on this platform; the verdict is "
                       "CONDITIONAL because a host cannot be failed on a number nobody took")
    else:
        gib = round(available / GIB, 2)
        band, status, note = band_for(gib)
        reasons.append(f"{gib} GiB available -> {band}: {note}")

    if band == "fail":
        reasons.append(f"the smallest thing this phase can load is {model}: "
                       f"~{MODEL_RESIDENT_MB} MB resident weights plus ~{RUNTIME_RESIDENT_MB} MB of "
                       f"runtime, i.e. ~{(MODEL_RESIDENT_MB + RUNTIME_RESIDENT_MB) / 1024:.2f} GiB "
                       f"before the OS, the editor and the browser")

    # -- GPU: reported, never assumed to be enough -------------------------------------------
    gpu = host.get("gpu") or {}
    if not gpu.get("present"):
        warnings.append(f"no NVIDIA GPU detected ({gpu.get('reason', 'unknown reason')}); "
                        f"CPU execution remains valid and is the fallback this plan names")
    else:
        free_mib = gpu.get("vram_free_mib", gpu.get("vram_total_mib", 0))
        if isinstance(free_mib, int) and free_mib < MIN_USEFUL_VRAM_MIB:
            warnings.append(f"{free_mib} MiB of VRAM free is below the {MIN_USEFUL_VRAM_MIB} MiB "
                            f"this phase assumes for a {MODEL_RESIDENT_MB} MB fp32 model plus a CUDA "
                            f"context; plan for CPU or an fp16 measurement, not a guaranteed GPU run")
        else:
            warnings.append(f"GPU reports {free_mib} MiB free; a 4 GB card is comfortable for a "
                            f"124M-parameter fp32 model and not for a multi-billion one")

    # -- dependencies ------------------------------------------------------------------------
    torch = host.get("torch") or {}
    if not torch.get("present"):
        approvals.append("G-2: install a torch build into a new virtual environment (none is "
                         "importable here)")
    elif not torch.get("cuda_available"):
        warnings.append("torch is present but CUDA is not available; the GPU path cannot run and "
                        "CPU execution is the measured fallback")
    transformers = host.get("transformers") or {}
    if not transformers.get("present"):
        approvals.append("G-2: install transformers alongside torch")

    # -- weights -----------------------------------------------------------------------------
    cache = host.get("hf_cache") or {}
    if not cache.get("present"):
        approvals.append(f"G-1: download {model} weights (~{CANDIDATE_WEIGHT_MB} MB) into the "
                         f"Hugging Face cache")
    else:
        size_mb = cache.get("bytes", 0) / MIB
        warnings.append(f"{model} weights are already cached ({size_mb:.0f} MB at "
                        f"{cache.get('cache_root')}); no download is needed")

    # -- page file: a cushion, never a substitute for RAM -------------------------------------
    if memory.get("known", False) and memory.get("available_page_file") == 0:
        warnings.append("the page file has no free capacity; the kernel's only option at the wall "
                        "is the OOM killer")

    if status != "FAIL" and not memory.get("known", True):
        pass  # CONDITIONAL is already recorded above
    return {
        "verdict": status,
        "band": band,
        "available_gib": gib,
        "reasons": reasons,
        "warnings": warnings,
        "approvals_required": approvals,
        "model": model,
        "model_resident_mb": MODEL_RESIDENT_MB,
        "runtime_resident_mb": RUNTIME_RESIDENT_MB,
        "download_estimate_mb": CANDIDATE_WEIGHT_MB + CANDIDATE_EXTRA_MB,
    }


# --------------------------------------------------------------------------- output
def _gib(value: Any) -> str:
    return f"{value / GIB:.2f} GiB" if isinstance(value, int) else "unknown"


def _mib(value: Any) -> str:
    return f"{value / MIB:.0f} MiB" if isinstance(value, int) else "unknown"


def _gpu_line(gpu: dict[str, Any]) -> str:
    if not gpu.get("present"):
        return f"none ({gpu.get('reason', 'no GPU reported')})"
    return (f"{gpu.get('name')} · {gpu.get('vram_total_mib')} MiB, "
            f"{gpu.get('vram_free_mib')} MiB free · driver {gpu.get('driver_version')} · "
            f"cc {gpu.get('compute_capability')}")


def _torch_line(torch: dict[str, Any]) -> str:
    if not torch.get("present"):
        return "absent"
    cuda = "cuda available" if torch.get("cuda_available") else "cuda NOT available"
    return f"{torch.get('version')} · {cuda}"


def _weights_line(cache: dict[str, Any], model: str) -> str:
    if not cache.get("present"):
        return "absent from every cache root searched"
    return f"cached, {_mib(cache.get('bytes'))} at {cache.get('cache_root')}"


def render(host: dict[str, Any], verdict: dict[str, Any]) -> str:
    memory = host["memory"]
    platform_info = host["platform"]
    reserve = memory.get("reserve_mb")
    # Every conditional string is built before the f-string, not inside it: Python 3.11 does not
    # allow line breaks in a replacement field, and this file is exercised by a 3.11 CI leg.
    usable = f" (usable after reserve: {_gib(memory.get('usable_available'))})" if reserve else ""
    build = f" · {platform_info['windows_build']}" if platform_info.get("windows_build") else ""
    venv = " (virtualenv)" if host["python"]["in_virtualenv"] else " (system interpreter)"
    lines = [
        "NOEMA — real-model host qualification",
        f"  {TOOL} v{TOOL_VERSION} · {host['generated_at']}",
        "",
        f"verdict              {verdict['verdict']}  ({verdict['band']})",
        f"available RAM        {_gib(memory.get('available'))}{usable}",
        f"total RAM            {_gib(memory.get('total'))}",
        f"page file / commit   {_gib(memory.get('total_page_file'))} total, "
        f"{_gib(memory.get('available_page_file'))} free",
        f"CPU                  {host['cpu']['logical_cpus']} logical · {host['cpu']['machine']}",
        f"OS                   {platform_info['system']} {platform_info['release']}{build}",
        f"GPU                  {_gpu_line(host['gpu'])}",
        f"python               {host['python']['version']}{venv}",
        f"torch                {_torch_line(host['torch'])}",
        f"transformers         {host['transformers'].get('version') or 'absent'}",
        f"{CANDIDATE_MODEL + ' weights':<21}{_weights_line(host['hf_cache'], CANDIDATE_MODEL)}",
        f"disk free            {_gib(host['disk'].get('free'))} at {host['disk'].get('path')}",
        "",
    ]
    for label, items in (("reason", verdict["reasons"]), ("warning", verdict["warnings"]),
                         ("approval required", verdict["approvals_required"])):
        lines.extend(f"  {label}: {item}" for item in items)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_windows_host.py",
        description="Read-only qualification of a host for NOEMA's real-model adapter. "
                    "Downloads nothing, installs nothing, changes nothing.")
    parser.add_argument("--json", type=Path, default=None,
                        help="write the full record here (the approval trail)")
    parser.add_argument("--reserve-mb", type=int, default=0,
                        help="RAM to keep for the OS and other processes when judging headroom")
    parser.add_argument("--model", default=CANDIDATE_MODEL,
                        help=f"model whose weights to look for (default {CANDIDATE_MODEL})")
    args = parser.parse_args(argv)
    if args.reserve_mb < 0:
        parser.error("--reserve-mb must not be negative")

    host = collect(reserve_mb=args.reserve_mb)
    verdict = evaluate(host, model=args.model)
    payload = {**host, "verdict": verdict}

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(render(host, verdict))
    if args.json:
        print(f"\nwrote {args.json}")

    return 3 if verdict["verdict"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
