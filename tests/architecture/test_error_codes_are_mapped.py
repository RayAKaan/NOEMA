"""Every `code` a domain error declares must have a status, or the API answers 500.

A typed error whose code is not in `api/errors.STATUS_BY_CODE` falls through to the default
status, which turns a refusal a client could act on into a server fault it cannot. This check is
static and total: it walks every `class X(NoemaError)` in the tree and asserts its code is mapped.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE_RE = re.compile(r"^class\s+(\w+)\s*\([^)]*NoemaError[^)]*\):\s*\n(?:.*?\n)*?\s+code\s*=\s*\"([A-Z_]+)\"",
                     re.M)


def declared_codes() -> dict[str, str]:
    found: dict[str, str] = {}
    for path in list((ROOT / "core").rglob("*.py")) + list((ROOT / "api").rglob("*.py")) + \
            list((ROOT / "store").rglob("*.py")):
        for name, code in CODE_RE.findall(path.read_text(encoding='utf-8')):
            found[code] = f"{path.name}:{name}"
    return found


def mapped_codes() -> set[str]:
    text = (ROOT / "api" / "errors.py").read_text(encoding='utf-8')
    block = text[text.index("STATUS_BY_CODE"):text.index("_DEFAULT_STATUS")]
    return set(re.findall(r'"([A-Z_]+)":\s*\d{3}', block))


def test_every_declared_code_has_a_status():
    declared = declared_codes()
    assert declared, "no codes parsed: the check would pass vacuously"
    unmapped = {code: where for code, where in declared.items() if code not in mapped_codes()}
    assert not unmapped, f"codes with no HTTP status: {unmapped}"


def test_the_new_refusals_keep_their_codes():
    mapped = mapped_codes()
    for code in ("FANOUT_REFUSED", "BUDGET_EXCEEDED", "DUPLICATE_REQUEST", "RUN_CANCELLED",
                 "STEERING_CLAIM_REFUSED", "DECISION_MODE_REFUSED"):
        assert code in mapped
