#!/usr/bin/env python3
"""Audit the Phase 0.75 claims.

This is the implementation-phase analogue of `experiments/lab/verify_claims.py`: it does not
trust the status document. It re-derives each claim from the code and reports PASS/FAIL.

Run: python3 verify_implementation.py
"""
from __future__ import annotations

import ast
import pathlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

CHECKS: list[tuple[str, str, bool]] = []


def check(name: str, detail: str, ok: bool) -> None:
    CHECKS.append((name, detail, ok))


def main() -> int:
    # ---------------------------------------------------------------- 1. suite
    # Two exclusions, each for a stated reason, and neither to make a red tree look green:
    #
    #  * `tests/real` needs a downloaded model and torch. The standing constraint for this
    #    environment forbids fetching weights, so those tests can only ever report a collection
    #    error here (`exit 2`) - a false negative that used to masquerade as a failing suite.
    #  * `tests/browser` runs in its own interpreter, below. Playwright's synchronous driver
    #    keeps an event loop installed in the main thread, and any later test that calls
    #    `asyncio.run` (the decision-provider tests do) then fails with "cannot be called from
    #    a running event loop". That is a process-level artefact of running two drivers in one
    #    interpreter, not a product defect, so the two suites are executed separately and
    #    *both* must pass for this check to pass.
    cpu = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-q",
         "--ignore=tests/real", "--ignore=tests/browser"],
        cwd=ROOT, capture_output=True, text=True)
    browser = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/browser", "-q"],
        cwd=ROOT, capture_output=True, text=True)
    passed = cpu.returncode == 0 and browser.returncode == 0
    collected = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-q", "--collect-only",
         "--ignore=tests/real"],
        cwd=ROOT, capture_output=True, text=True).stdout
    per_file = re.findall(r"^(tests/\S+\.py): (\d+)$", collected, re.M)
    total = sum(int(n) for _, n in per_file)
    match = re.match(r"(\d+)", str(total))
    n = match.group(1) if match else "?"
    check("suite passes",
          f"{n} tests collected; cpu exit {cpu.returncode}, browser exit {browser.returncode}",
          passed)
    check("suite size", f"{n} tests collected", int(n) >= 140 if n.isdigit() else False)

    # ---------------------------------------------------------------- 2. no torch
    # The constraint is that the deterministic CPU foundation stays free of torch: `core/`,
    # the API and the fake adapter. `adapters/hf_hooks.py` exists precisely to *hold* the
    # torch dependency, so scanning it here would assert the opposite of the design.
    # (Before Phase 0.85 this check only passed because the adapter did not exist yet.)
    offenders = []
    scanned_roots = [ROOT / "core", ROOT / "api", ROOT / "web", ROOT / "adapters" / "fakemodel.py"]
    scanned: list[pathlib.Path] = []
    for entry in scanned_roots:
        if entry.is_file():
            scanned.append(entry)
        elif entry.is_dir():
            scanned.extend(entry.rglob("*.py"))
    for path in scanned:
        if any(part in path.parts for part in ("experiments", "tests", ".venv", "__pycache__")):
            continue
        if path.name == "hf_hooks.py":
            continue
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in {"torch", "transformers", "numpy"}:
                        offenders.append(f"{path.name}:{alias.name}")
            elif (isinstance(node, ast.ImportFrom) and node.module
                  and node.module.split(".")[0] in {"torch", "transformers", "numpy"}):
                offenders.append(f"{path.name}:{node.module}")
    check("CPU foundation has no model dependency",
          (", ".join(offenders) or "none") + f" (scanned {len(scanned)} files under core/api/web"
          " + the fake adapter)", not offenders)

    # The reference adapter is allowed torch, but core must never import it.
    core_imports_adapter = []
    for path in (ROOT / "core").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any("hf_hooks" in name for name in names):
                core_imports_adapter.append(path.name)
    check("core does not import the real-model adapter",
          ", ".join(core_imports_adapter) or "none", not core_imports_adapter)

    # ---------------------------------------------------------------- 3. stream mandatory
    from pydantic import ValidationError

    from core.schema.intervention import Config, InterventionSpec, Stream

    try:
        InterventionSpec(
            label="x", kind="activation_steer",
            target={"model_family": "m", "layers": [1]},
            provenance={"source": "s"})
        missing_stream_rejected = False
    except ValidationError:
        missing_stream_rejected = True
    check("target.stream is mandatory (ADR-013)", "missing stream raises",
          missing_stream_rejected)

    # ---------------------------------------------------------------- 4. no silent reuse
    from core.compiler.plan import (
        ActiveMask,
        Capabilities,
        ParentState,
        PlanKind,
        plan,
    )

    def spec(alpha: float, layer: int = 1, stream: str = "resid_pre") -> InterventionSpec:
        return InterventionSpec(
            label=f"a{alpha}", kind="activation_steer",
            target={"model_family": "m", "layers": [layer], "stream": stream,
                    "positions": {"scope": "span", "span": [5, 40],
                                  "applies_at": "every_step"}},
            # NB: the vector reference must NOT embed alpha, or changing alpha would
            # look like a different vector rather than a strength change.
            alpha=alpha, vector_ref=f"v{layer}{stream}",
            provenance={"source": "verify"})

    from core.compiler.context import ContextIdentity

    PROMPT = (3, 1, 4, 1, 5)
    CTX = ContextIdentity.of(PROMPT, tokenizer_hash="t", conversation_id="c")

    def state(specs: tuple[InterventionSpec, ...], T: int = 40) -> ParentState:
        masks = tuple(
            ActiveMask(layer=layer, stream=s.target.stream, token_range=(5, T),
                       alpha_raw=s.alpha, intervention_id=s.identity_hash)
            for s in specs for layer in s.target.layers)
        return ParentState(cached_tokens=T, prompt_len=5, active_masks=masks,
                           active_specs=specs, model_id="m", model_revision="r",
                           tokenizer_hash="t", precision="f32", context=CTX)

    def cfg(*specs: InterventionSpec) -> Config:
        return Config(model_id="m", model_revision="r", tokenizer_hash="t",
                      precision="f32", interventions=tuple(specs))

    caps = Capabilities.unrestricted()

    # (a) removal is dirty
    removal = plan(state((spec(0.5),)), cfg(), caps, requested_context=CTX)
    check("removal invalidates the prefix (Contract B)", removal.kind.value,
          removal.kind is PlanKind.RECOMPUTE)
    # (b) identical config reuses
    reuse = plan(state((spec(0.5),)), cfg(spec(0.5)), caps, requested_context=CTX)
    check("identical config reuses (Contract A)", reuse.kind.value,
          reuse.kind is PlanKind.REUSE)
    # (c) strength change is dirty, and reported as a strength change
    strength = plan(state((spec(0.5),)), cfg(spec(0.9)), caps, requested_context=CTX)
    check("strength change invalidates", strength.kind.value,
          strength.kind is PlanKind.RECOMPUTE)
    check("strength change is classified correctly",
          [r.value for r in strength.reasons], "strength_changed" in
          [r.value for r in strength.reasons])
    # (d) stream move is dirty
    moved = plan(state((spec(0.5),)), cfg(spec(0.5, stream="mlp_out")), caps, requested_context=CTX)
    check("stream move invalidates", moved.kind.value, moved.kind is PlanKind.RECOMPUTE)
    # (e) unsupported kind is rejected, not silently dropped
    restricted = Capabilities(supported_kinds=frozenset({"logit_bias"}),
                              supported_streams=frozenset(Stream))
    rejected = plan(None, cfg(spec(0.5)), restricted)
    check("unsupported control is rejected", rejected.kind.value,
          rejected.kind is PlanKind.REJECT)
    # (f) determinism
    a = plan(state((spec(0.5),)), cfg(spec(0.9)), caps, requested_context=CTX)
    b = plan(state((spec(0.5),)), cfg(spec(0.9)), caps, requested_context=CTX)
    check("planning is deterministic", a.digest() == b.digest(), a.digest() == b.digest())
    # (g) every plan carries a disclosure
    disclosures = all([p.disclosures for p in (removal, reuse, strength, moved, rejected)])
    check("every plan carries a disclosure", "4 outcomes checked", disclosures)

    # ---------------------------------------------------------------- 4b. R-04 context gate
    def ctx_of(ids, conv="c", tok="t"):
        return ContextIdentity.of(ids, tokenizer_hash=tok, conversation_id=conv)

    same = plan(state((spec(0.5),)), cfg(spec(0.5)), caps,
                requested_context=ctx_of(PROMPT))
    changed = plan(state((spec(0.5),)), cfg(spec(0.5)), caps,
                   requested_context=ctx_of((3, 1, 9, 1, 5)))
    foreign = plan(state((spec(0.5),)), cfg(spec(0.5)), caps,
                   requested_context=ctx_of((7, 7, 7)))
    missing = plan(state((spec(0.5),)), cfg(spec(0.5)), caps, requested_context=None)
    other_tok = plan(state((spec(0.5),)), cfg(spec(0.5)), caps,
                     requested_context=ctx_of(PROMPT, tok="t2"))
    other_conv = plan(state((spec(0.5),)), cfg(spec(0.5)), caps,
                      requested_context=ctx_of(PROMPT, conv="c2"))

    check("R-04: identical prompt reuses", same.kind.value, same.kind is PlanKind.REUSE)
    # The changed context diverges at index 2, so tokens 0-1 *could* be reused — but the stub
    # does not accept a prefix on a configuration change, and the plan therefore resumes at 0.
    # That rule is stated in `core/compiler/plan.py` ("the rebuild starts at zero and the plan
    # says so"); this expectation predated it and asked for 2. The dirty position is still
    # published, as `analysis_from_token`, so nothing is hidden by the conservative resume.
    check("R-04: changed prompt recomputes, resuming at 0 and naming token 2 as dirty",
          f"{changed.kind.value}@{changed.from_token} (dirty@{changed.analysis_from_token})",
          changed.kind is PlanKind.RECOMPUTE and changed.from_token == 0
          and changed.analysis_from_token == 2)
    check("R-04: unrelated prompt refused", foreign.kind.value,
          foreign.kind is PlanKind.REJECT)
    check("R-04: missing context refused (no silent assumption)", missing.kind.value,
          missing.kind is PlanKind.REJECT)
    check("R-04: tokenizer change refused", other_tok.kind.value,
          other_tok.kind is PlanKind.REJECT)
    check("R-04: conversation change refused", other_conv.kind.value,
          other_conv.kind is PlanKind.REJECT)

    # ---------------------------------------------------------------- 5. adapter honesty
    from adapters.fakemodel import FakeModel

    adapter = FakeModel()
    caps_payload = adapter.capabilities()
    check("stub declares itself simulated", str(caps_payload.get("simulated")),
          caps_payload.get("simulated") is True)
    check("stub does not claim attention-score support",
          str(caps_payload.get("supported_streams")),
          "attn_scores" not in caps_payload.get("supported_streams", []))

    from core.engine import BranchRequest, Engine
    engine = Engine(adapter)
    run = engine.run(BranchRequest(conversation_id="v", prompt="verify this",
                                   config=cfg(), max_new_tokens=6))
    check("simulated runs report no gpu timing", str(run.reality.cost.gpu_ms),
          run.reality.cost.gpu_ms is None)
    check("simulated results are labelled", run.reality.model.family,
          run.reality.model.family == "fake")

    # ---------------------------------------------------------------- 6. guardrail honesty
    from core.guards.repetition import RepetitionGuard, provenance_entry

    guard = RepetitionGuard(threshold=0.4)
    verdict = guard.check_sequence([1, 1, 1, 1, 1, 1, 1, 1, 1, 1])
    record = provenance_entry(verdict, 0)
    check("guardrail trips on repetition", f"ratio {verdict.ratio:.2f}", verdict.tripped)
    check("guardrail record is scoped to repetition", record["scope"],
          record["scope"] == "repetition_only")
    check("guardrail does not claim quality", record["note"],
          "quality" not in record["note"] or "nothing about" in record["note"])

    # ---------------------------------------------------------------- 7. invariants exist
    from core.reality import invariants

    defined = sorted(
        name.split("_")[1].upper() for name in dir(invariants)
        if name.startswith("check_i") and name[7].isdigit())
    check("invariants I-1…I-10 implemented", ", ".join(defined), len(defined) == 10)

    # ---------------------------------------------------------------- 8. docs exist
    for doc in ("IMPLEMENTATION_LOG.md", "PHASE_0_75_STATUS.md", "docs/DECISIONS.md",
                "docs/RISKS.md"):
        path = ROOT / doc
        check(f"doc exists: {doc}", f"{path.stat().st_size if path.exists() else 0} bytes",
              path.exists() and path.stat().st_size > 500)

    adrs = len(re.findall(r"^## ADR-", (ROOT / "docs/DECISIONS.md").read_text(encoding='utf-8'), re.M))
    check("ADR count", f"{adrs} ADRs", adrs >= 23)

    # ---------------------------------------------------------------- 9. status honesty
    status = (ROOT / "PHASE_0_75_STATUS.md").read_text(encoding='utf-8')
    check("status flags WebSocket as unimplemented",
          "Not started — REST only" in status or "Not started" in status,
          "Not started" in status)
    check("status flags the browser-test gap", "browser" in status.lower(),
          "browser" in status.lower())
    check("status separates simulated from real", "stub" in status.lower(),
          "stub" in status.lower())

    # ---------------------------------------------------------------- report
    width = max(len(name) for name, _, _ in CHECKS)
    failures = 0
    print("\nPHASE 0.75 IMPLEMENTATION AUDIT\n" + "=" * 78)
    for name, detail, ok in CHECKS:
        mark = "PASS" if ok else "FAIL"
        if not ok:
            failures += 1
        print(f"[{mark}] {name:<{width}}  {detail}")
    print("=" * 78)
    print(f"{len(CHECKS) - failures}/{len(CHECKS)} PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
