"""A compiler substitute for the checks that do not need type inference.

This environment has no `tsc` (DW-21), so the five classes of error that a compiler would catch
first are checked here by reading the tree: an import that does not resolve, a named import that
is not exported, value use of the React UMD global in a module, a member plucked off the store
that the store does not have, and a configuration field the store does not carry.

Every one of these found a real defect in this pass — five field names and one import — which is
why they are a permanent gate rather than a one-off script.
"""
from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web" / "src"
FILES = sorted(list(WEB.rglob("*.ts")) + list(WEB.rglob("*.tsx")))


def strip(text: str) -> str:
    """Comments out. Line comments first: a `//` line containing `/*` (a path like /api/*)
    would otherwise open a block comment and swallow the rest of the file."""
    text = re.sub(r"(?<!:)//[^\n]*", "", text)
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def resolve(origin: Path, spec: str) -> Path | None:
    base = origin.parent / spec
    for candidate in (base, Path(f"{base}.ts"), Path(f"{base}.tsx"),
                      base / "index.ts", base / "index.tsx"):
        if candidate.is_file():
            return candidate.resolve()
    return None


def exports_of(path: Path) -> set[str]:
    text = strip(path.read_text(encoding='utf-8'))
    names = set(re.findall(
        r"export\s+(?:async\s+)?(?:function|const|class|interface|type|enum)\s+(\w+)", text))
    if re.search(r"export\s+default", text):
        names.add("default")
    for block in re.findall(r"export\s*\{([^}]*)\}", text):
        for part in block.split(","):
            part = part.replace("type ", "").strip()
            if part:
                names.add(part.split(" as ")[-1].strip())
    return names


EXPORTS = {path.resolve(): exports_of(path) for path in FILES}


def test_every_relative_import_resolves():
    unresolved = []
    for path in FILES:
        for spec in re.findall(r'from\s+"(\.[^"]+)"', strip(path.read_text(encoding='utf-8'))):
            if resolve(path, spec) is None:
                unresolved.append(f"{path.relative_to(WEB)} -> {spec}")
    assert not unresolved, unresolved


def test_every_named_import_is_actually_exported():
    """This is the check that caught `type BranchPayload` being imported from `lib/api`, which
    re-exports nothing: api.ts imports it from types/api and does not forward it."""
    missing = []
    for path in FILES:
        text = strip(path.read_text(encoding='utf-8'))
        for clause, spec in re.findall(r'import\s+(?:type\s+)?([^;]+?)\s+from\s+"(\.[^"]+)"',
                                       text, re.S):
            target = resolve(path, spec)
            if target is None:
                continue
            named = re.search(r"\{([^}]*)\}", clause)
            if not named:
                continue
            for part in named.group(1).split(","):
                part = part.replace("type ", "").strip()
                if not part:
                    continue
                symbol = part.split(" as ")[0].strip()
                if symbol not in EXPORTS.get(target, set()):
                    missing.append(f"{path.relative_to(WEB)}: {symbol} from {target.name}")
    assert not missing, missing


def test_no_value_use_of_the_react_umd_global():
    """`React.ChangeEvent` in a type position is legal; `React.createElement` in a module that
    never imported React is TS2686."""
    offenders = []
    for path in FILES:
        text = strip(path.read_text(encoding='utf-8'))
        if re.search(r"import\s+(React\b|\*\s+as\s+React)", text):
            continue
        for name in re.findall(r"\bReact\.(\w+)", text):
            if name[0].islower() or name in ("createElement", "Fragment", "memo", "forwardRef"):
                offenders.append(f"{path.relative_to(WEB)}: React.{name}")
    assert not offenders, offenders


def _interface(name: str) -> set[str]:
    text = strip((WEB / "state" / "store.tsx").read_text(encoding='utf-8'))
    match = re.search(rf"export interface {name}\s*\{{(.*?)^\}}", text, re.S | re.M)
    assert match, f"{name} not found in store.tsx"
    return set(re.findall(r"^\s+(\w+)\??:", match.group(1), re.M))


def test_everything_plucked_from_the_store_exists_on_it():
    value, actions = _interface("StoreValue"), _interface("StoreActions")
    problems = []
    for path in FILES:
        text = strip(path.read_text(encoding='utf-8'))
        for block in re.findall(r"const\s*\{([^}]*)\}\s*=\s*useStore\(\)", text):
            for part in block.split(","):
                name = part.split(":")[0].strip()
                if name and name not in value:
                    problems.append(f"{path.relative_to(WEB)}: {name}")
        for name in re.findall(r"actions\.(\w+)\s*\(", text):
            if name not in actions:
                problems.append(f"{path.relative_to(WEB)}: actions.{name}")
    assert not problems, problems


def test_every_config_field_read_exists_on_ControlConfig():
    """This caught `state.config.max_new_tokens` (the wire name) where the store calls it
    `maxNewTokens`, and `guardrail_threshold` where it calls it `guardrail`."""
    members = _interface("ControlConfig")
    problems = []
    for path in FILES:
        for name in re.findall(r"state\.config\.(\w+)", strip(path.read_text(encoding='utf-8'))):
            if name not in members:
                problems.append(f"{path.relative_to(WEB)}: state.config.{name}")
    assert not problems, problems


def test_every_graph_style_has_its_own_layout():
    styles = re.findall(r'id:\s*"([a-z]+)"',
                        strip((WEB / "graph" / "styles.ts").read_text(encoding='utf-8')))
    layouts = dict(re.findall(r"^\s+(\w+):\s*(\w+Layout),",
                              strip((WEB / "graph" / "layout.ts").read_text(encoding='utf-8')), re.M))
    assert len(styles) == 6, styles
    assert set(styles) == set(layouts), (
        f"styles without a layout: {set(styles) - set(layouts)}")
    assert len(set(layouts.values())) == 6, "two styles share a layout implementation"


def test_no_component_mutates_the_store_outside_the_actions_object():
    """A dispatch inside a component is a second writer. The store exposes actions for exactly
    this reason, and the deep-link hook's rule (one writer per value) depends on it."""
    offenders = []
    for path in FILES:
        text = strip(path.read_text(encoding='utf-8'))
        if path.name == "store.tsx" or "useStore()" not in text:
            continue   # the provider owns dispatch; nobody else may reach it
        if re.search(r"\bdispatch\(", text):
            offenders.append(str(path.relative_to(WEB)))
    assert not offenders, offenders
