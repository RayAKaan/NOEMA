"""Decide whether *this* host can execute the LAYA evaluation — before anything is downloaded.

The question this answers is narrow and mechanical: given the checkpoint's resident size and what is
already running on the machine, is there room to load it? A "yes" here is not a promise that LAYA is
accurate or fast; it is the precondition for finding out.

    python3 experiments/laya/verify_host.py                 # all three candidates + the hybrid
    python3 experiments/laya/verify_host.py --for english   # one of them
    python3 experiments/laya/verify_host.py --reserve-mb 950   # leave room for GPT-2 + NOEMA
    python3 experiments/laya/verify_host.py --json host.json   # the profile, for an approval record

Three limits are real and only the smallest matters:

* `MemTotal` — the machine's RAM;
* `MemAvailable` — what the kernel thinks it can hand out without swapping;
* the **cgroup ceiling** — `memory.max` on cgroup v2 (or `limit_in_bytes` on v1) minus what the
  group already uses. A container that reports 1.9 GB total inside a 32 GB host is bounded by the
  container, not by the host, and no amount of closing applications on the host changes it.

`MemAvailable` is measured, not hoped for: it already counts reclaimable page cache. The cgroup
figure is the harder one, so the effective number is `min(MemAvailable, cgroup_free)`.

Exit status is 0 when at least one requested candidate fits, 3 when none does. Nothing is downloaded,
nothing is started, and no `laya` import happens: the check has to work on a machine that has none of
this installed yet.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "experiments" / "laya") not in sys.path:
    sys.path.insert(0, str(ROOT / "experiments" / "laya"))

CONFIGS = ROOT / "experiments" / "laya" / "configs"
CANDIDATES = ("english", "typed-decisions", "multilingual")

#: Runtime outside the weights, measured in Phase 1.3/1.5: python + torch + transformers + laya.
#: `services/laya/start.sh` preflights the same figure.
BASE_RUNTIME_MB = 260

#: The acceptance criterion, in one place: the brief asks for a host with at least 4 GB free RAM and
#: prefers 8 GB. A host below `POLICY_MIN_MB` cannot qualify however well a candidate "fits", because
#: the checkpoint has to share the machine with the generation model, the OS and a page cache.
POLICY_MIN_MB = 4096
POLICY_PREFERRED_MB = 8192

#: What the executing host should still hold after the checkpoint is resident: page cache for the
#: weight file, the allocator's slack, and the OS. Below this a "fits" is a claim about a machine
#: that is about to swap, and a swapping encoder produces a latency number about the swap device.
HEADROOM_FRACTION = 0.15
HEADROOM_MIN_MB = 300


# --------------------------------------------------------------------------- probes
def read_meminfo(path: Path | str = "/proc/meminfo") -> dict[str, int]:
    """`/proc/meminfo` in MB, keys lowercased with `_kb` stripped."""
    values: dict[str, int] = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts and parts[0].isdigit():
            values[key.strip().lower()] = int(int(parts[0]) / 1024)
    return values


def read_cgroup(roots: Sequence[Path | str] = ("/sys/fs/cgroup",)) -> dict[str, Any]:
    """The effective memory ceiling of the cgroup this process is in, in MB, where one exists.

    cgroup v2 puts the limits in the group's own directory; the path comes from
    `/proc/self/cgroup` (`0::/user` -> `/sys/fs/cgroup/user`). cgroup v1 keeps a single hierarchy
    under `/sys/fs/cgroup/memory`. Both are read without assuming which is in use.
    """
    out: dict[str, Any] = {"version": None, "limit_mb": None, "used_mb": None, "swap_limit_mb": None}
    try:
        memberships = Path("/proc/self/cgroup").read_text(encoding='utf-8').splitlines()
    except OSError:
        memberships = []

    for line in memberships:
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        hierarchy, controllers, path = parts
        if hierarchy == "0" and not controllers:                      # cgroup v2
            for root in roots:
                group = Path(root) / path.lstrip("/")
                if (group / "memory.max").exists():
                    out["version"] = 2
                    out["limit_mb"] = _as_mb(group / "memory.max")
                    out["used_mb"] = _as_mb(group / "memory.current")
                    out["swap_limit_mb"] = _as_mb(group / "memory.swap.max")
                    return out
        elif "memory" in controllers.split(","):                      # cgroup v1
            group = Path(roots[0]) / "memory"
            if (group / "memory.limit_in_bytes").exists():
                out["version"] = 1
                out["limit_mb"] = _as_mb(group / "memory.limit_in_bytes")
                out["used_mb"] = _as_mb(group / "memory.usage_in_bytes")
                return out
    return out


def _as_mb(path: Path) -> int | None:
    try:
        raw = path.read_text(encoding='utf-8').strip()
    except OSError:
        return None
    if raw in ("max", ""):
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    # cgroup v1 reports "no limit" as a huge page-aligned number.
    if value > 1 << 60:
        return None
    return int(value / (1024 * 1024))


def cpu_flags() -> set[str]:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding='utf-8').splitlines():
            if line.startswith("flags"):
                return set(line.split(":", 1)[1].split())
    except OSError:
        pass
    return set()


def cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding='utf-8').splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def disk(path: Path) -> dict[str, int]:
    usage = shutil.disk_usage(path)
    return {"total_mb": usage.total // (1024 * 1024),
            "free_mb": usage.free // (1024 * 1024)}


def package_version(name: str) -> str | None:
    try:
        from importlib.metadata import PackageNotFoundError, version

        try:
            return version(name)
        except PackageNotFoundError:
            return None
    except Exception:                                   # pragma: no cover - python < 3.8
        return None


def module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def huggingface_cache_mb() -> int:
    root = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
    hub = root / "hub"
    if not hub.exists():
        return 0
    total = 0
    for direct in hub.rglob("*"):
        try:
            if direct.is_file():
                total += direct.stat().st_size
        except OSError:
            continue
    return total // (1024 * 1024)


def cached_checkpoints(alias_subfolders: dict[str, str | None]) -> dict[str, bool]:
    """Whether a checkpoint's weight file is already in the local Hub cache.

    A snapshot directory is content-addressed and the file may be a symlink into `blobs/`, so the
    check is "a `model.safetensors` exists under the right subfolder of some snapshot", which is what
    an offline load needs.
    """
    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    snapshots = hub / "models--convaiinnovations--laya" / "snapshots"
    found: dict[str, bool] = {}
    for alias, subfolder in alias_subfolders.items():
        present = False
        if snapshots.exists():
            for snapshot in snapshots.iterdir():
                candidate = snapshot / subfolder if subfolder else snapshot
                if (candidate / "model.safetensors").exists():
                    present = True
                    break
        found[alias] = present
    return found


# --------------------------------------------------------------------------- arithmetic
@dataclass
class Candidate:
    alias: str
    config: str
    repo: str
    subfolder: str | None
    revision: str
    weights_mb: int
    needed_mb: int
    available_mb: int
    headroom_mb: int
    verdict: str
    reasons: list[str] = field(default_factory=list)

    def fits(self) -> bool:
        return self.verdict == "GO"


def load_candidate(alias: str) -> dict[str, Any]:
    name = alias.replace("-", "_")
    path = CONFIGS / f"laya_{name}.json"
    document = json.loads(path.read_text(encoding='utf-8'))
    service = document["service"]
    return {
        "alias": alias,
        "config": str(path.relative_to(ROOT)),
        "repo": service["served_from"]["repo"],
        "subfolder": service["served_from"]["subfolder"],
        "revision": document["expected_revision"],
        "weights_mb": int(service.get("resident_fp32_mb") or
                          round(service.get("weights_bytes", 0) * 2 / 1_000_000)),
    }


def evaluate_host(host: dict[str, Any], candidates: Sequence[dict[str, Any]],
                  *, reserve_mb: int = 0) -> list[Candidate]:
    results: list[Candidate] = []
    for spec in candidates:
        needed = BASE_RUNTIME_MB + spec["weights_mb"] + reserve_mb
        headroom = max(HEADROOM_MIN_MB, int(needed * HEADROOM_FRACTION))
        available = host["effective_available_mb"]
        reasons: list[str] = []
        if available >= needed + headroom:
            verdict = "GO"
        elif available >= needed:
            verdict = "TIGHT"
            reasons.append(f"fits with {available - needed} MB to spare, below the "
                           f"{headroom} MB this script asks for as headroom")
        else:
            verdict = "NO-GO"
            reasons.append(f"short by {needed - available} MB")
        if available < needed and host.get("swap_mb", 0) == 0:
            reasons.append("no swap, so there is no cushion at all")
        if spec["weights_mb"] and not host["cpu"].get("avx2"):
            verdict = "NO-GO"
            reasons.append("no AVX2: this torch build would run the encoder without its fast kernels")
        if host["effective_available_mb"] < host["mem_available_mb"]:
            reasons.append(f"bounded by the cgroup ({host['cgroup'].get('limit_mb')} MB), not by "
                           f"MemAvailable ({host['mem_available_mb']} MB)")
        results.append(Candidate(
            alias=spec["alias"], config=spec["config"], repo=spec["repo"],
            subfolder=spec["subfolder"], revision=spec["revision"],
            weights_mb=spec["weights_mb"], needed_mb=needed, available_mb=available,
            headroom_mb=headroom, verdict=verdict, reasons=reasons))
    return results


def host_profile(*, reserve_mb: int = 0) -> dict[str, Any]:
    mem = read_meminfo()
    group = read_cgroup()
    cgroup_free = None
    if group.get("limit_mb") and group.get("used_mb") is not None:
        cgroup_free = max(0, group["limit_mb"] - group["used_mb"])
    mem_available = mem.get("memavailable", 0)
    effective = min(mem_available, cgroup_free) if cgroup_free is not None else mem_available
    flags = cpu_flags()
    return {
        "captured_at": _now(),
        "hostname": platform.node(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": {"version": platform.python_version(), "executable": sys.executable,
                   "required": ">=3.10"},
        "memory": {"mem_total_mb": mem.get("memtotal"), "mem_available_mb": mem_available,
                   "mem_free_mb": mem.get("memfree"), "swap_mb": mem.get("swaptotal", 0)},
        "mem_available_mb": mem_available,
        "cgroup": {**group, "free_mb": cgroup_free},
        "effective_available_mb": effective,
        "cpu": {"count": os.cpu_count(), "model": cpu_model(),
                "avx2": "avx2" in flags, "avx512f": "avx512f" in flags,
                "f16c": "f16c" in flags, "fma": "fma" in flags},
        "disk": {"root": disk(Path("/")), "cwd": disk(ROOT),
                 "hf_cache_mb": huggingface_cache_mb()},
        "packages": {name: package_version(name) for name in
                     ("laya", "vegaml", "torch", "transformers", "safetensors", "numpy",
                      "huggingface_hub", "cryptography", "fastapi", "uvicorn")},
        "modules_present": {name: module_present(name) for name in
                            ("laya", "torch", "transformers", "huggingface_hub")},
        "checkpoints": {"cached": cached_checkpoints({alias: (
                             json.loads((CONFIGS / f"laya_{alias.replace('-', '_')}.json").read_text(encoding='utf-8'))
                             ["service"]["served_from"]["subfolder"]) for alias in CANDIDATES})},
        "reserve_mb": reserve_mb,
    }


def _now() -> str:
    import time

    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# --------------------------------------------------------------------------- reporting
def print_host(host: dict[str, Any]) -> None:
    memory = host["memory"]
    group = host["cgroup"]
    print(f"host        {host['hostname']}  kernel {host['kernel']}  {host['machine']}")
    print(f"python      {host['python']['version']} ({host['python']['executable']})")
    print(f"memory      {memory['mem_total_mb']} MB total, {memory['mem_available_mb']} MB "
          f"available, {memory['swap_mb']} MB swap")
    if group.get("limit_mb"):
        print(f"cgroup v{group['version']}   limit {group['limit_mb']} MB, used "
              f"{group['used_mb']} MB, free {group['free_mb']} MB")
    print(f"cpu         {host['cpu']['count']} cores, {host['cpu']['model']}, "
          f"avx2={host['cpu']['avx2']} avx512f={host['cpu']['avx512f']}")
    print(f"disk        {host['disk']['root']['free_mb']} MB free on / · "
          f"hf cache {host['disk']['hf_cache_mb']} MB")
    present = {name: version for name, version in host["packages"].items() if version}
    absent = [name for name, version in host["packages"].items() if not version]
    print(f"packages    {present or 'none'}")
    print(f"absent      {absent}")
    cached = host["checkpoints"]["cached"]
    print(f"weights     cached: {cached if any(cached.values()) else 'none (nothing downloaded)'}")
    print(f"effective   {host['effective_available_mb']} MB usable"
          + (f" (reserving {host['reserve_mb']} MB for other processes)"
             if host["reserve_mb"] else ""))


def print_candidates(candidates: Sequence[Candidate]) -> None:
    print("\ncandidate            weights   needs   available   verdict   why")
    for candidate in candidates:
        where = candidate.subfolder or "(root)"
        print(f"  {candidate.alias:18} {candidate.weights_mb:6}  {candidate.needed_mb:6}  "
              f"{candidate.available_mb:9}   {candidate.verdict:8}  "
              f"{candidate.repo}/{where} @ {candidate.revision[:12]}…")
        for reason in candidate.reasons:
            print(f"      - {reason}")


def print_policy(host: dict[str, Any]) -> dict[str, Any]:
    """Measure this host against the acceptance criterion, not only against the candidates."""
    available = host["effective_available_mb"]
    total = host["memory"].get("mem_total_mb") or 0
    passes = available >= POLICY_MIN_MB
    preferred = available >= POLICY_PREFERRED_MB
    print(f"\npolicy      >= {POLICY_MIN_MB} MB free RAM required "
          f"(>= {POLICY_PREFERRED_MB} MB preferred)")
    if passes:
        print(f"            {available} MB usable: "
              f"{'preferred tier' if preferred else 'minimum tier'}")
    else:
        reachable = "and its total RAM is below the requirement, so idling it cannot qualify" \
            if total < POLICY_MIN_MB else "so freeing this host may qualify it"
        print(f"            {available} MB usable of {total} MB total: below the minimum, {reachable}")
    return {"required_mb": POLICY_MIN_MB, "preferred_mb": POLICY_PREFERRED_MB,
            "available_mb": available, "total_mb": total,
            "passes": passes, "preferred": preferred}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--for", dest="aliases", nargs="*", default=list(CANDIDATES),
                        choices=list(CANDIDATES) + [[]], metavar="ALIAS")
    parser.add_argument("--reserve-mb", type=int, default=0,
                        help="room to leave for processes that must run beside LAYA, e.g. "
                             "--reserve-mb 950 for GPT-2 (~750) + the NOEMA backend (~200)")
    parser.add_argument("--json", type=Path, default=None,
                        help="write the host profile and verdicts to this file")
    args = parser.parse_args(argv)

    host = host_profile(reserve_mb=args.reserve_mb)
    specs = [load_candidate(alias) for alias in args.aliases]
    candidates = evaluate_host(host, specs, reserve_mb=args.reserve_mb)

    print_host(host)
    print_candidates(candidates)

    fits = [candidate for candidate in candidates if candidate.fits()]
    policy = print_policy(host)
    print(f"\n{'READY' if fits and policy['passes'] else 'NOT READY'}: "
          f"{len(fits)} of {len(candidates)} candidate(s) fit this host"
          + ("" if fits and policy['passes'] else " — nothing was downloaded or started"))
    if args.json:
        payload = {"host": host, "candidates": [asdict(candidate) for candidate in candidates],
                   "policy": policy, "verdict": "READY" if fits and policy["passes"] else "NOT READY"}
        args.json.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        print(f"wrote {args.json}")
    return 0 if fits and policy["passes"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
