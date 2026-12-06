"""Phase 1.18 — one version, agreed on by every artifact that declares one."""
from __future__ import annotations

import json
import pathlib
import re

from core.version import ROOT, build_info, version


def test_pyproject_is_the_authority():
    text = (ROOT / "pyproject.toml").read_text(encoding='utf-8')
    declared = re.search(r'^version = "([^"]+)"', text, re.M).group(1)
    assert version() == declared


def test_the_web_package_agrees():
    package = json.loads((ROOT / "web" / "package.json").read_text(encoding='utf-8'))
    assert package["version"] == version(), (
        "web/package.json has drifted from pyproject.toml; a release whose two halves disagree "
        "is not a release")


def test_the_changelog_has_an_entry_for_this_version():
    path = ROOT / "CHANGELOG.md"
    assert path.exists(), "a released version needs a changelog"
    assert version() in path.read_text(encoding='utf-8')


def test_build_info_names_the_schema_in_force():
    info = build_info()
    assert info["version"] == version()
    assert info["reality_schema"]
