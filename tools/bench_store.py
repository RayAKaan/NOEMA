#!/usr/bin/env python3
"""Measure store/read-path cost on this host. Not a correctness test.

    python tools/bench_store.py --sizes 200 500
    python tools/bench_store.py --sizes 500 --no-backup

Seeds N Realities through the real FastAPI app (fake provider) into a temporary store, then times
the read surfaces a user touches and backup/verify/restore. It prints one JSON object per size.
Numbers are measured, never extrapolated; run it on the machine you care about.

The insert cost is dominated by durable writes (fsync, SQLite commit) and the checkpoint index
rewrite, which grows with the number of checkpoints. That is why per-op time rises with N; this
tool exists to make that visible rather than assumed.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from adapters.fakemodel import FakeModel  # noqa: E402
from api.app import create_app  # noqa: E402
from store.backup import backup, restore, verify  # noqa: E402


def _config() -> dict:
    return {"model_id": "fake-16", "model_revision": "fake-r1",
            "tokenizer_hash": FakeModel().tokenizer_hash, "precision": "float32",
            "interventions": [], "temperature": 0.0}


def _timed(fn):
    start = time.perf_counter()
    value = fn()
    return time.perf_counter() - start, value


def measure(n: int, root: Path, *, with_backup: bool, max_new_tokens: int) -> dict:
    store = root / f"store-{n}"
    result: dict = {"n": n}
    body = {"conversation_id": f"bench{n}", "prompt": "bench probe", "config": _config(),
            "max_new_tokens": max_new_tokens, "with_guardrail": False}
    with TestClient(create_app(str(store))) as client:
        client.post("/api/branch", json=body)  # warm imports and first-run caches

        ids: list[str] = []
        start = time.perf_counter()
        for i in range(n):
            response = client.post("/api/branch", json=body)
            if response.status_code != 200:
                result["error"] = f"branch {i}: {response.status_code} {response.text[:200]}"
                return result
            ids.append(response.json()["reality"]["reality_id"])
            if (i + 1) % 100 == 0:
                print(f"  n={n}: inserted {i + 1}", file=sys.stderr, flush=True)
        insert = time.perf_counter() - start
        result["insert_total_s"] = round(insert, 3)
        result["insert_per_op_ms"] = round(insert / n * 1000, 2)

        t, graph = _timed(lambda: client.get(f"/api/graph/bench{n}").json())
        result["graph_ms"] = round(t * 1000, 1)
        result["graph_nodes"] = len(graph["nodes"])

        t, convo = _timed(lambda: client.get(f"/api/conversation/bench{n}").json())
        result["conversation_ms"] = round(t * 1000, 1)
        result["conversation_turns"] = convo["count"]

        t, _ = _timed(lambda: client.get("/api/conversations").json())
        result["conversations_list_ms"] = round(t * 1000, 1)

        t, _ = _timed(lambda: client.get("/api/compare",
                                         params={"a": ids[0], "b": ids[-1]}).json())
        result["compare_ms"] = round(t * 1000, 1)

        t, _ = _timed(lambda: client.get("/api/documents").json())
        result["documents_list_ms"] = round(t * 1000, 1)

    if with_backup:
        dest = root / f"backup-{n}"
        t, manifest = _timed(lambda: backup(store, dest, note="bench"))
        result["backup_ms"] = round(t * 1000, 1)
        result["backup_files"] = manifest.get("file_count", 0)
        t, _ = _timed(lambda: verify(dest))
        result["verify_ms"] = round(t * 1000, 1)
        result["verify_ok"] = True
        restored = root / f"restored-{n}"
        t, _ = _timed(lambda: restore(dest, restored))
        result["restore_ms"] = round(t * 1000, 1)
        result["restore_ok"] = True
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark NOEMA's store and read paths.")
    parser.add_argument("--sizes", type=int, nargs="+", default=[200, 500])
    parser.add_argument("--max-new-tokens", type=int, default=2)
    parser.add_argument("--no-backup", action="store_true",
                        help="skip backup/verify/restore (they copy every file)")
    args = parser.parse_args(argv)

    root = Path(tempfile.mkdtemp(prefix="noema-bench-"))
    print(f"root: {root}", file=sys.stderr, flush=True)
    results = []
    try:
        for n in args.sizes:
            print(f"== n={n} ==", file=sys.stderr, flush=True)
            row = measure(n, root, with_backup=not args.no_backup,
                          max_new_tokens=args.max_new_tokens)
            results.append(row)
            print(json.dumps(row), flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
