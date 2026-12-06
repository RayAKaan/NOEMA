"""Compare two Phase 1.0 experiment directories and separate noise from disagreement.

    python3 -m experiments.check_reproducibility DIR_A DIR_B

Reproducibility is a claim about *results*, not about bytes. A run that produces the same
tokens, fingerprints, config hashes and coverage but takes 30 ms longer is reproducible; a
run that produces different tokens is not, and no amount of timing tolerance makes it so.

So this tool classifies every differing leaf into one of two buckets:

* **volatile** - wall-clock durations, memory readings, and randomly generated identifiers.
  These differ between any two runs by construction.
* **substantive** - everything else. Any substantive difference is a failure.

`size_bytes` is deliberately *not* volatile: the size of a serialised KV cache is a function
of the model geometry and must reproduce exactly. Only durations and identifiers are excused.

Exit code 0 when there are no substantive differences, 1 otherwise, so this can gate a
release rather than merely inform one.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

#: Keys whose values cannot be expected to match across runs.
VOLATILE_KEY_PATTERNS = [
    r"(^|_)ms($|_)",      # every duration: prefill_ms, engine_run_ms, decode_ms_per_token
    r"(^|_)ms$",
    r"seconds",
    r"elapsed",
    r"latency",
    r"rss",
    r"^(created_at|captured_at|timestamp|generated|started_at|finished_at)$",
    r"(^|_)at$",
    r"reality_id",
    r"checkpoint_id",
    r"^(git|peak_rss_mb)$",
    r"wall",
    r"duration",
]
_VOLATILE = [re.compile(p) for p in VOLATILE_KEY_PATTERNS]

#: Values that are ids even when their key is not obviously one.
_ID_VALUE = re.compile(r"^(r_|ckpt_)[0-9a-f]{8,}$")


def is_volatile(key: str, value: Any) -> bool:
    if any(p.search(key) for p in _VOLATILE):
        return True
    return isinstance(value, str) and bool(_ID_VALUE.match(value))


def is_provenance(path: str) -> bool:
    """Fields that describe *which code* ran, not what it produced.

    Two runs at different commits are exactly the comparison a release check wants to make,
    so a differing git head is reported as context and not as a failure. Every other
    difference still has to be explained by timing or an identifier.
    """
    return ".git." in f".{path}" or path.endswith("git.dirty") or path == "git"


def walk(x: Any, y: Any, path: str = "") -> list[tuple[str, str, Any]]:
    """Every differing leaf, as (path, description, the left-hand value).

    The raw value is carried so the volatility test can look at what a field *is* - a
    `r_...` id under a key called `a` is still an id - rather than only at its name.
    """
    if isinstance(x, dict) and isinstance(y, dict):
        out: list[tuple[str, str, Any]] = []
        for k in sorted(set(x) | set(y)):
            out += walk(x.get(k), y.get(k), f"{path}.{k}" if path else k)
        return out
    if isinstance(x, list) and isinstance(y, list):
        if len(x) != len(y):
            return [(path, f"length {len(x)} != {len(y)}", None)]
        out = []
        for i, (a, b) in enumerate(zip(x, y)):
            out += walk(a, b, f"{path}[{i}]")
        return out
    if x != y:
        return [(path, f"{x!r} != {y!r}", x)]
    return []


def compare(dir_a: Path, dir_b: Path) -> dict[str, Any]:
    # A previous comparison's own output lives in the directory it describes, so it would
    # report itself as "present in one run only". Excluded rather than special-cased later.
    names = sorted({p.name for p in dir_a.glob("*.json")}
                   | {p.name for p in dir_b.glob("*.json")}) 
    names = [n for n in names if n != "reproducibility.json"]
    # The manifest embeds the git state and the capture time; both are recorded facts about a
    # run rather than results, and both legitimately differ.
    report: dict[str, Any] = {"artefacts": {}, "substantive": [], "volatile": [],
                              "provenance": []}

    for name in names:
        fa, fb = dir_a / name, dir_b / name
        if not fa.exists() or not fb.exists():
            entry = {"status": "missing", "detail": f"{fa.exists()=} {fb.exists()=}"}
            report["artefacts"][name] = entry
            report["substantive"].append({"artefact": name, "path": "-",
                                          "detail": "present in one run only"})
            continue
        diffs = walk(json.loads(fa.read_text(encoding='utf-8')), json.loads(fb.read_text(encoding='utf-8')))
        substantive, volatile, provenance = [], [], []
        for path, detail, raw in diffs:
            key = path.rsplit(".", 1)[-1]
            if is_provenance(path):
                provenance.append({"path": path, "detail": detail})
            elif is_volatile(key, raw):
                volatile.append({"path": path, "detail": detail})
            else:
                substantive.append({"path": path, "detail": detail})
        report["artefacts"][name] = {
            "status": "identical" if not diffs else ("volatile-only" if not substantive
                                                     else "SUBSTANTIVE"),
            "differences": len(diffs),
            "substantive": len(substantive),
            "volatile": len(volatile),
        }
        for d in substantive:
            report["substantive"].append({"artefact": name, **d})
        for d in volatile:
            report["volatile"].append({"artefact": name, **d})
        for d in provenance:
            report["provenance"].append({"artefact": name, **d})

    report["ok"] = not report["substantive"]
    report["summary"] = {
        "artefacts": len(names),
        "provenance_differences": len(report["provenance"]),
        "identical": sum(1 for v in report["artefacts"].values()
                         if v.get("status") == "identical"),
        "volatile_only": sum(1 for v in report["artefacts"].values()
                             if v.get("status") == "volatile-only"),
        "substantive": sum(1 for v in report["artefacts"].values()
                           if v.get("status") == "SUBSTANTIVE"),
    }
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dir_a")
    ap.add_argument("dir_b")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args(argv)

    a, b = Path(args.dir_a), Path(args.dir_b)
    report = compare(a, b)
    s = report["summary"]
    print(f"compared {s['artefacts']} artefacts in {a.name} vs {b.name}")
    print(f"  identical:      {s['identical']}")
    print(f"  volatile only:  {s['volatile_only']}")
    print(f"  SUBSTANTIVE:    {s['substantive']}")
    if report["provenance"]:
        print(f"  provenance differs ({len(report['provenance'])} field(s) - the runs were "
              f"made at different commits or states; this is not a result difference)")
        for item in report["provenance"]:
            print(f"    {item['artefact']} :: {item['path']}: {item['detail'][:100]}")
    for item in report["substantive"]:
        print(f"    {item['artefact']} :: {item['path']}: {item['detail'][:140]}")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2))
        print(f"  wrote {args.json_out}")
    print("RESULT:", "REPRODUCIBLE" if report["ok"] else "NOT REPRODUCIBLE")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
