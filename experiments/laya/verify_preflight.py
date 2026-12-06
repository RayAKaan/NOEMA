"""Everything Phase 1.5 must be able to prove *before* a single weight is loaded.

One command, and every reproducibility claim the phase makes is either checked or reported as
unverifiable here:

    python3 experiments/laya/verify_preflight.py
    python3 experiments/laya/verify_preflight.py --url http://127.0.0.1:8731   # also probe a service

What it checks, in the order a failure would hurt:

1. **Datasets** — the file hashes to the digest its manifest records, and the split counts are the
   ones the frozen reports quote.
2. **Experiment manifests** — `manifest.py --verify` for both datasets: the ruleset source, the
   dataset digest and every stored number still agree.
3. **Candidate configurations** — each LAYA config's alias, repository, subfolder and revision are
   consistent with the pinned release's own tables (`laya.router.DEFAULT_MODELS`,
   `laya.revisions.PINNED_REVISIONS`), its URL is loopback, and its dataset and manifest exist.
   The hybrid config's secondary arm must equal the LAYA config it names, so the two cannot drift.
4. **Dependency lock** — every exact pin in `services/laya/requirements.lock` is compared with what
   is installed; equality is the only pass. Range pins are reported as a weakness rather than a
   failure, because upstream publishes ranges.
5. **Result schemas** — every stored result file is validated against `result_schema.py`.
6. **Service** — only when `--url` is given: the adapter's own `health()` against a real service.

Exit status: 0 when nothing failed (warnings allowed), 1 when any check failed. A *skip* is never
silent — it prints why, because "not checked" and "checked and fine" must not look the same.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Callable, Sequence

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT / "experiments" / "laya"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import dataset_paths  # noqa: E402
import manifest as experiment_manifest  # noqa: E402
import result_schema  # noqa: E402

HERE = Path(__file__).resolve().parent
CONFIGS = HERE / "configs"
LOCK = ROOT / "services" / "laya" / "requirements.lock"

PASS, FAIL, WARN, SKIP = "PASS", "FAIL", "WARN", "SKIP"


class Report:
    """A list of checks with a colourless verdict column, and a non-zero exit if anything failed."""

    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, verdict: str, name: str, detail: str = "") -> None:
        self.rows.append((verdict, name, detail))

    def check(self, name: str, fn: Callable[[], tuple[str, str] | None]) -> None:
        try:
            outcome = fn()
        except Exception as exc:                                   # a check that cannot run is a failure
            self.add(FAIL, name, f"{type(exc).__name__}: {exc}")
            return
        verdict, detail = outcome or (PASS, "")
        self.add(verdict, name, detail)

    def failed(self) -> int:
        return sum(1 for verdict, _, _ in self.rows if verdict == FAIL)

    def print(self) -> None:
        width = max((len(name) for _, name, _ in self.rows), default=10)
        for verdict, name, detail in self.rows:
            print(f"  {verdict:4}  {name:<{width}}  {detail}")


# --------------------------------------------------------------------------- 1. datasets
def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def check_datasets(report: Report) -> None:
    for name, (dataset, dataset_manifest) in sorted(dataset_paths.DATASETS.items()):
        def one(name: str = name, dataset: Path = dataset,
                dataset_manifest: Path = dataset_manifest) -> tuple[str, str]:
            if not dataset.exists():
                return FAIL, f"{dataset} is missing"
            recorded = json.loads(dataset_manifest.read_text(encoding='utf-8'))
            digest = _sha256(dataset)
            if recorded.get("digest") != digest:
                return FAIL, (f"digest {digest[:19]}… does not match the manifest's "
                              f"{str(recorded.get('digest'))[:19]}…")
            rows = [json.loads(line) for line in dataset.read_text(encoding='utf-8').splitlines() if line.strip()]
            counts: dict[str, int] = {}
            for row in rows:
                counts[row["split"]] = counts.get(row["split"], 0) + 1
            expected = recorded.get("splits") or {}
            if expected and counts != {k: v for k, v in expected.items() if isinstance(v, int)}:
                return FAIL, f"splits {counts} do not match the manifest's {expected}"
            return PASS, (f"{len(rows)} rows, splits {counts}, "
                          f"version {recorded.get('version')}, digest {digest[:19]}…")
        report.check(f"dataset {name}", one)


# --------------------------------------------------------------------------- 2. manifests
def check_experiment_manifests(report: Report) -> None:
    for name in sorted(dataset_paths.DATASETS):
        def one(name: str = name) -> tuple[str, str]:
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = experiment_manifest.verify(name)
            output = " ".join(buffer.getvalue().split())
            if code != 0:
                return FAIL, output[:400] or "verification failed"
            return PASS, output[:400] or "recorded numbers, source digest and dataset agree"
        report.check(f"manifest {name}", one)


# --------------------------------------------------------------------------- 3. configurations
def _laya_tables() -> dict[str, Any] | None:
    """The pinned release's own alias/revision tables, or `None` when it is not installed."""
    try:
        from laya.revisions import PINNED_REVISIONS
        from laya.router import DEFAULT_MODELS, STANDALONE_MODELS
    except Exception:
        return None
    return {"models": dict(DEFAULT_MODELS), "standalone": dict(STANDALONE_MODELS),
            "revisions": dict(PINNED_REVISIONS)}


def _config_files() -> list[Path]:
    return sorted(CONFIGS.glob("*.json"))


def _laya_provider_block(config: dict[str, Any]) -> dict[str, Any]:
    keys = ("provider", "base_url", "model", "expected_checkpoint", "expected_revision",
            "api_key", "timeout_s", "connect_timeout_s", "health_cache_s")
    return {key: config.get(key) for key in keys}


def check_configs(report: Report) -> None:
    tables = _laya_tables()
    files = _config_files()
    if not files:
        report.add(FAIL, "configurations", f"no configs in {CONFIGS}")
        return
    report.add(PASS if len(files) >= 4 else WARN, "configurations",
               f"{len(files)} files: {', '.join(path.stem for path in files)}")

    if tables is None:
        report.add(SKIP, "config pins vs the pinned release",
                   "laya is not importable from this interpreter, so upstream's own tables "
                   "(laya.router / laya.revisions) cannot be read here")
    else:
        from laya.revisions import PINNED_REVISIONS
        from laya.router import DEFAULT_MODELS

    for path in files:
        config = json.loads(path.read_text(encoding='utf-8'))

        def shape(path: Path = path, config: dict[str, Any] = config) -> tuple[str, str]:
            problems = []
            evaluation = config.get("evaluation") or {}
            if evaluation.get("dataset") not in dataset_paths.DATASETS:
                problems.append(f"evaluation.dataset {evaluation.get('dataset')!r} is not a known dataset")
            for key in ("dataset_path", "manifest"):
                if not (ROOT / str(evaluation.get(key, ""))).exists():
                    problems.append(f"evaluation.{key} does not exist")
            if not evaluation.get("splits"):
                problems.append("evaluation.splits is missing")
            if problems:
                return FAIL, "; ".join(problems)
            return PASS, (f"{config.get('provider')}; dataset {evaluation['dataset']} "
                          f"v{evaluation.get('dataset_version')}; "
                          f"splits {evaluation['splits'].get('held_out')} held out")
        report.check(f"{path.name} shape", shape)

        if config.get("provider") == "laya":
            def pins(path: Path = path, config: dict[str, Any] = config,
                     tables: dict[str, Any] | None = tables) -> tuple[str, str]:
                base_url = str(config.get("base_url", ""))
                if not re.match(r"^http://(127\.0\.0\.1|localhost|\[::1\]):\d+$", base_url):
                    return FAIL, f"base_url {base_url!r} is not a loopback http URL"
                alias = config.get("model")
                served = config.get("service", {}).get("served_from") or {}
                if tables is None:
                    return SKIP, f"{alias}: upstream tables unavailable in this interpreter"
                from laya.revisions import PINNED_REVISIONS
                from laya.router import DEFAULT_MODELS

                if alias not in DEFAULT_MODELS:
                    return FAIL, f"{alias!r} is not an alias of the pinned release"
                repo, subfolder = DEFAULT_MODELS[alias]
                if config.get("expected_checkpoint") != repo:
                    return FAIL, (f"expected_checkpoint {config.get('expected_checkpoint')!r} is not "
                                  f"the repository the release loads for {alias!r} ({repo!r})")
                if served.get("repo") != repo or served.get("subfolder") != subfolder:
                    return FAIL, (f"service.served_from {served.get('repo')!r}/"
                                  f"{served.get('subfolder')!r} does not match the release's "
                                  f"{repo!r}/{subfolder!r}")
                reviewed = PINNED_REVISIONS.get(repo)
                if config.get("expected_revision") != reviewed:
                    return FAIL, (f"expected_revision {str(config.get('expected_revision'))[:12]}… "
                                  f"is not the reviewed pin for {repo!r} "
                                  f"({str(reviewed)[:12]}…)")
                if served.get("revision") != reviewed:
                    return FAIL, "service.served_from.revision disagrees with expected_revision"
                return PASS, (f"{alias} -> {repo}"
                              + (f"/{subfolder}" if subfolder else " (bundle root)")
                              + f" @ {str(reviewed)[:12]}…")
            report.check(f"{path.name} pins", pins)

        elif config.get("provider") == "hybrid":
            def arms(path: Path = path, config: dict[str, Any] = config) -> tuple[str, str]:
                from core.decision.provider import PROVIDER_NAMES
                from core.decision.taxonomy import LABELS

                primary = (config.get("primary") or {}).get("provider", "deterministic")
                if primary not in PROVIDER_NAMES:
                    return FAIL, f"primary provider {primary!r} is not a product provider name"
                secondary = config.get("secondary") or {}
                if secondary.get("provider") != "laya":
                    return FAIL, f"secondary provider {secondary.get('provider')!r} is not laya"
                defer_on = config.get("defer_on") or []
                unknown = [label for label in defer_on if label not in LABELS]
                if not defer_on or unknown:
                    return FAIL, f"defer_on {defer_on} is empty or names unknown labels {unknown}"
                matching = [p for p in _config_files()
                            if json.loads(p.read_text(encoding='utf-8')).get("provider") == "laya"
                            and json.loads(p.read_text(encoding='utf-8')).get("model") == secondary.get("model")]
                if not matching:
                    return FAIL, (f"no LAYA config for model {secondary.get('model')!r}, so the "
                                  "secondary arm has no pin to agree with")
                reference = _laya_provider_block(json.loads(matching[0].read_text(encoding='utf-8')))
                if _laya_provider_block(secondary) != reference:
                    return FAIL, f"secondary arm differs from {matching[0].name}"
                return PASS, (f"{primary} first; laya {secondary.get('model')} on {defer_on}; "
                              f"secondary equals {matching[0].name}")
            report.check(f"{path.name} arms", arms)

        else:
            report.add(WARN, f"{path.name}", f"unrecognised provider {config.get('provider')!r}")


# --------------------------------------------------------------------------- 4. lock
def check_lock(report: Report) -> None:
    if not LOCK.exists():
        report.add(FAIL, "requirements.lock", f"{LOCK} is missing")
        return
    from importlib.metadata import PackageNotFoundError, version

    text = LOCK.read_text(encoding='utf-8')
    exact = re.findall(r"^([A-Za-z0-9_.\-]+)==([^\s#]+)", text, re.MULTILINE)
    ranges = re.findall(r"^([A-Za-z0-9_.\-]+)>=([^\s#]+)", text, re.MULTILINE)
    if not exact:
        report.add(FAIL, "requirements.lock", "no exact pins found")

    for name, pinned in exact:
        try:
            installed = version(name)
        except PackageNotFoundError:
            report.add(SKIP, f"lock {name}", f"pinned {pinned}, not installed in this interpreter")
            continue
        if installed != pinned:
            report.add(FAIL, f"lock {name}", f"pinned {pinned}, installed {installed}")
        else:
            report.add(PASS, f"lock {name}", f"{installed}")

    for name, floor in ranges:
        try:
            installed = version(name)
        except PackageNotFoundError:
            report.add(SKIP, f"lock {name}", f">={floor}, not installed in this interpreter")
            continue
        report.add(WARN, f"lock {name}",
                   f"range >={floor}, installed {installed}: not reproducible byte-for-byte")


# --------------------------------------------------------------------------- 5. results
def check_results(report: Report) -> None:
    results = sorted((HERE / "results").glob("eval_*.json"))
    if not results:
        report.add(WARN, "result schemas", "no stored result files to validate")
        return
    bad = 0
    table = []
    without_name: list[str] = []
    for path in results:
        document = json.loads(path.read_text(encoding='utf-8'))
        problems = result_schema.validate(document)
        if problems:
            bad += 1
            report.add(FAIL, f"{path.name}", "; ".join(problems[:3]))
            continue
        if "name" not in document["dataset"]:
            without_name.append(path.name)
        table.append(f"{document['provider']}/{document['dataset'].get('version')}/"
                     f"{document['split']}="
                     f"{document.get('accuracy', 'not evaluated')}")
    report.add(PASS if not bad else FAIL, "result schemas",
               f"{len(results)} files, {bad} malformed")
    if without_name:
        report.add(WARN, "dataset.name",
                   f"{len(without_name)} frozen result files predate the field "
                   f"(e.g. {without_name[0]}); they are evidence and are not rewritten")
    if table:
        report.add(PASS, "stored results", ", ".join(table))


# --------------------------------------------------------------------------- 6. service
def check_service(report: Report, url: str) -> None:
    import asyncio

    def one() -> tuple[str, str]:
        from core.decision.providers.laya_http import LayaHTTPDecisionProvider

        config = json.loads((CONFIGS / "laya_english.json").read_text(encoding='utf-8'))
        provider = LayaHTTPDecisionProvider(base_url=url, model=config["model"],
                                            expected_checkpoint=config["expected_checkpoint"],
                                            expected_revision=config["expected_revision"])

        async def main():
            health = await provider.health(force=True)
            await provider.close()
            return health

        health = asyncio.run(main())
        detail = (f"{health.state}: {health.detail}"
                  + (f" [revision {health.checkpoint_revision}]"
                     if health.checkpoint_revision else ""))
        return (PASS if health.ready else FAIL), detail
    report.check(f"service {url}", one)


# --------------------------------------------------------------------------- main
def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default=None,
                        help="also probe a running LAYA service through the adapter's health()")
    args = parser.parse_args(argv)

    report = Report()
    check_datasets(report)
    check_experiment_manifests(report)
    check_configs(report)
    check_lock(report)
    check_results(report)
    if args.url:
        check_service(report, args.url)

    report.print()
    failed = report.failed()
    verdict = "READY" if failed == 0 else "NOT READY"
    print(f"\n{verdict}: {len(report.rows)} checks, {failed} failed, "
          f"{sum(1 for v, _, _ in report.rows if v == WARN)} warnings, "
          f"{sum(1 for v, _, _ in report.rows if v == SKIP)} skipped")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
