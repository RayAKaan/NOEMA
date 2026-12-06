"""Phase 1.18 — one version, one place it comes from.

A release whose Python package, web package and changelog disagree about their version is not
a release. `pyproject.toml` is authoritative for the package; this module reads it rather than
duplicating the number, and `tests/architecture/test_version_consistency.py` refuses a tree
where the web package or the changelog has drifted.
"""
from __future__ import annotations

import functools
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


@functools.lru_cache(maxsize=1)
def version() -> str:
    pyproject = ROOT / "pyproject.toml"
    for line in pyproject.read_text(encoding='utf-8').splitlines():
        if line.startswith("version ="):
            return line.split("=", 1)[1].strip().strip('"')
    raise RuntimeError("pyproject.toml declares no version")  # pragma: no cover


def build_info() -> dict[str, str]:
    """What a bug report needs first: the version, the schema, the phase."""
    from core.reality.model import Reality

    return {
        "version": version(),
        "name": "noema",
        "reality_schema": str(Reality.__dataclass_fields__["schema_version"].default),
        "phase": "1.18",
    }
