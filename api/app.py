"""FastAPI application (Track F, server half).

Contract source: `docs/API_AND_WEBSOCKET_SPEC.md` §3–§9.

Non-negotiable behaviours implemented here rather than in the client:

* **The plan is shown before it costs anything.** `POST /branch` with `dry_run=true` returns
  the compiler's decision, its disclosure sentences, and a digest. The client echoes the
  digest back to execute, so the user cannot be handed a different operation than the one
  that was priced.
* **Refusals are first class.** An unsupported control returns 422 with the compiler's
  reason — never a 200 with the control silently dropped.
* **`simulated` is on every payload** that contains model output, so the UI cannot present
  fake-model results as model behaviour.
* **No endpoint can serve a cached result under a different config**, because every read
  goes through the same Reality document the compiler wrote.
"""
from __future__ import annotations

import contextlib
import os
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from adapters.fakemodel import FakeModel
from api import services as api_services
from api.errors import StoreNotReady, payload_for, status_for
from core import document as doc_model
from core.checkpoint.store import CheckpointStore
from core.compiler.plan import PlanKind
from core.compiler.plan import plan as compile_plan
from core.decision import (
    DecisionOrchestrator,
    Mode,
    PolicyConfig,
    build_request,
    load_provider,
)
from core.decision.records import DecisionRecordStore
from core.decision.shadow import ModePolicy, ShadowLog
from core.engine import BranchRequest, Engine
from core.errors import CapabilityUnsupported, NoemaError
from core.fanout import execute_fanout, plan_fanout
from core.reality.graph import RealityGraph
from core.reality.invariants import check_all
from core.reality.model import RelationType, RuntimeIdentity
from core.retry import retry as retry_attempt
from core.runtime.transparency import runtime_document, verify_reuse
from core.schema.intervention import Config, InterventionSpec
from core.selection import classify_reality
from core.streaming import DuplicateRun, RunRegistry, sse_stream
from store.attempts import AttemptStore
from store.conversations import ConversationStore
from store.documents import DocumentReadOnly, DocumentStore
from store.reality_store import RealityStore
from store.startup import apply_decision, resolve_startup


# --------------------------------------------------------------------------- #
# Request / response models (these are the wire contract)
# --------------------------------------------------------------------------- #
class DecisionPreviewBody(BaseModel):
    """The compact state a decision is made over. No ids, no transcript, bounded text."""

    user_request: str = Field(min_length=1, max_length=4000)
    current_mode: Literal["chat", "explore", "graph", "compare"] = "chat"
    selected_reality_count: int = Field(default=0, ge=0, le=64)
    selected_reality_types: list[str] = Field(default_factory=list, max_length=64)
    context_summary: str = Field(default="", max_length=400)
    has_runtime_selection: bool = False
    deadline_ms: int = Field(default=2000, ge=1, le=30000)

class BranchRequestBody(BaseModel):
    conversation_id: str
    prompt: str
    config: Config
    label: str = ""
    max_new_tokens: int = Field(default=40, ge=1, le=4096)
    parent_reality_id: str | None = None
    relation: RelationType = RelationType.ROOT
    guardrail_threshold: float = Field(default=0.40, ge=0.0, le=1.0)
    with_guardrail: bool = True
    dry_run: bool = False
    confirm_plan_digest: str | None = None

    # ---- Phase 1.2: exact token continuation --------------------------------
    #
    # `continue_from_parent` changes what `prompt` *means*: from "the whole prompt text,
    # please tokenise it" to "the text to append after the parent's stored tokens". The
    # parent's ids come from the server's own record, so nothing is reconstructed.
    #
    # Additive and defaulted, so a pre-1.2 client keeps its exact behaviour and its run is
    # recorded as `token_provenance.source == "text"` with `exact: False`.
    continue_from_parent: bool = False
    # A caller that already holds the sequence (a proxy, an evaluation harness) may send it.
    # It is validated against the parent's stored ids, never trusted on its own; see
    # core/continuation.py. Preferred shape is still server-side retrieval by id.
    prompt_token_ids: list[int] | None = None
    # Optional staleness guard: fail if the parent no longer holds this many tokens, rather
    # than silently continuing from a parent that grew (or was truncated) since the client
    # read it.
    expect_parent_token_count: int | None = None


class FanoutBody(BaseModel):
    """One request, N children. Axes are explicit: nothing is varied by default."""

    conversation_id: str
    parent_reality_id: str
    config: Config
    prompt: str = ""
    n: int | None = None
    alphas: list[float] | None = None
    temperatures: list[float] | None = None
    seeds: list[int] | None = None
    max_new_tokens: int = 40
    budget: int = 4000


class RenameBody(BaseModel):
    """A user title. Trimmed server-side; the client's copy is not trusted for that."""

    title: str = Field(min_length=1, max_length=200)


class PlanResponse(BaseModel):
    kind: Literal["reuse", "recompute", "reject"]
    from_token: int | None
    reasons: list[str]
    dirty_sites: list[list[Any]]
    disclosures: list[str]
    digest: str
    estimated_cost_ms: float | None
    tokens_to_recompute: int
    analysis_from_token: int | None = None
    coverage: dict[str, Any] | None = None
    simulated: bool


class BranchResponse(BaseModel):
    reality: dict[str, Any]
    plan: PlanResponse
    tokens: list[int]
    guardrail_records: list[dict[str, Any]]
    simulated: bool


def _decoder_for(adapter: Any) -> Any:
    """The adapter's detokeniser, or None when it has none.

    Injected into `ConversationStore` rather than imported by it: the store layer must not
    know which model is loaded, and a title that cannot be decoded degrades to
    `title_source: "unavailable"` instead of failing the list.
    """
    decode = getattr(adapter, "decode", None)
    if decode is None:
        return None

    def decoder(ids: Any) -> str:
        text = decode(list(ids))
        return text if isinstance(text, str) else str(text)

    return decoder


def _is_simulated(adapter: Any) -> bool:
    """One definition, used by every path that has to label a payload.

    The dry-run and reject paths used to pass a literal `True`, so a real-model process
    would have priced and refused operations while labelling them simulated.
    """
    return bool(getattr(adapter, "is_simulated", True))


def _plan_response(p, simulated: bool) -> PlanResponse:  # type: ignore[no-untyped-def]
    return PlanResponse(
        kind=p.kind.value, from_token=p.from_token,
        reasons=[r.value for r in p.reasons],
        dirty_sites=[[layer, s.value, pos] for layer, s, pos in p.dirty_sites],
        disclosures=list(p.disclosures), digest=p.digest(),
        estimated_cost_ms=p.estimated_cost_ms,
        tokens_to_recompute=p.tokens_to_recompute,
        # Phase 1.0: what execution will really do with the cache, in positions, plus where
        # the dirty analysis found the first change. Both additive; the old fields keep
        # their meaning, and `tokens_to_recompute` is now the truthful number rather than
        # the idealised one.
        analysis_from_token=p.analysis_from_token,
        coverage=p.coverage.as_dict() if p.coverage else None,
        simulated=simulated)



# --------------------------------------------------------------------------- #
# Adapter selection (Phase 0.9.2)
# --------------------------------------------------------------------------- #
def build_adapter(kind: str | None = None, model_id: str | None = None,
                  revision: str | None = None, device: str | None = None,
                  dtype_name: str | None = None,
                  load_in_4bit: bool | None = None) -> tuple[Any, RuntimeIdentity]:
    """Choose the execution adapter from the environment, defaulting to the fake one.

    Selection is explicit and logged in `/api/health`, because the whole product rests on
    the caller being able to tell a simulated run from a real one. Nothing here changes the
    wire contract: both adapters implement the same Protocol in `core.engine`, and
    `simulated` continues to be derived from the Reality the engine wrote.

    `NOEMA_ADAPTER` accepts:

    * `fakemodel` (default) - the deterministic stand-in.
    * `hf` - a real Hugging Face causal LM through `adapters.hf_hooks.HFHooksAdapter`.
      Requires weights already in the local HF cache (`local_files_only=True`); this path
      never reaches the network.

    `NOEMA_LOAD_IN_4BIT=1` loads the `hf` model as NF4 4-bit with double quantisation on
    CUDA. That is the supported path for Qwen2.5-1.5B on a 4 GB card; without it the model
    is loaded at `NOEMA_DTYPE` and must fit whole.
    """
    chosen = (kind or os.environ.get("NOEMA_ADAPTER", "fakemodel")).strip().lower()
    adapter: Any

    if chosen in ("", "fakemodel", "fake"):
        adapter = FakeModel()
        return adapter, RuntimeIdentity(adapter="fakemodel", version="0.1.0", engine="cpu")

    if chosen in ("hf", "hf_hooks", "real"):
        from adapters.hf_hooks import HFHooksAdapter

        quant_flag = os.environ.get("NOEMA_LOAD_IN_4BIT", "0").strip().lower()
        quant = (load_in_4bit if load_in_4bit is not None
                 else quant_flag in ("1", "true", "yes", "on"))
        adapter = HFHooksAdapter(
            model_id=model_id or os.environ.get("NOEMA_MODEL_ID", "gpt2"),
            device=device or os.environ.get("NOEMA_DEVICE", "cpu"),
            dtype_name=dtype_name or os.environ.get("NOEMA_DTYPE", "float32"),
            revision=revision or os.environ.get("NOEMA_MODEL_REVISION", "main"),
            load_in_4bit=quant,
        ).load()
        caps = adapter.capabilities()
        device_name = str(adapter.device)
        return adapter, RuntimeIdentity(
            adapter="hf_hooks",
            version=str(caps.get("precision", "float32")),
            engine=device_name,
            cuda=device_name if device_name.startswith("cuda") else None,
        )

    raise RuntimeError(
        f"NOEMA_ADAPTER={chosen!r} is not a known adapter; use 'fakemodel' or 'hf'")


# --------------------------------------------------------------------------- #
# App factory
# --------------------------------------------------------------------------- #
def create_app(store_dir: str | None = None) -> FastAPI:
    app = FastAPI(title="NOEMA", version="0.1.0",
                  description="Inference-control interaction platform (Phase 0.75, simulated model)")
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    adapter, runtime = build_adapter()

    # ---- Phase 1.12: the startup gate (D-6, §8.3, §11.10) ----------------------- #
    #
    # Nothing below this block may open, create or write the store, and this is the only
    # place a store is built. That is what makes a blocked startup unable to poison its own
    # migration: the destination does not exist until the gate has decided it may.
    gate_env = dict(os.environ)
    if store_dir is not None:
        gate_env["NOEMA_STORE_DIR"] = str(store_dir)
    decision = resolve_startup(env=gate_env)
    if decision.exit_code != 0:
        # Prints the state, both paths and the one-line remedy, then exits with the
        # documented code. A blocked startup is an operator message, not a traceback.
        apply_decision(decision)
    data_dir = decision.store_dir
    read_only = not decision.writable
    store = RealityStore(data_dir, read_only=read_only)
    attempts = AttemptStore(data_dir, read_only=read_only)
    conversation_store = ConversationStore(data_dir, decode=_decoder_for(adapter),
                                           read_only=read_only)
    document_store = DocumentStore(data_dir)

    # Durable checkpoints (Phase 1.0). On by default, because a product that silently
    # forgets every cache between requests is the thing this phase exists to fix; off with
    # `NOEMA_CHECKPOINTS=off` for deployments that would rather not write the bytes. When it
    # is off, `Reality.checkpoint_id` stays null and no field claims otherwise.
    checkpoint_store = None
    if not read_only and os.environ.get(
            "NOEMA_CHECKPOINTS", "on").strip().lower() not in ("off", "0", "false"):
        checkpoint_dir = os.environ.get(
            "NOEMA_CHECKPOINT_DIR", str(Path(data_dir) / "checkpoints"))
        checkpoint_store = CheckpointStore(checkpoint_dir)
    engine = Engine(adapter, runtime=runtime, checkpoint_store=checkpoint_store,
                    checkpoint_ttl_seconds=float(
                        os.environ.get("NOEMA_CHECKPOINT_TTL_SECONDS", "86400")))
    graph = RealityGraph()

    # ---- Phase 1.3: the decision subsystem ---------------------------------- #
    #
    # Off by default, and off means *absent*: no provider object, no HTTP client, no import of
    # anything model-shaped. A deployment that never turns this on pays nothing for it, which is
    # what "LAYA must not be a dependency" has to mean in practice.
    #
    # Every setting is an environment variable so that a test can point a provider at a stub
    # service without editing code, and so that a deployment pins the checkpoint in one place.
    def _decision_orchestrator() -> DecisionOrchestrator:
        mode = Mode.parse(os.environ.get("NOEMA_DECISION_MODE", "disabled"))
        provider_name = os.environ.get("NOEMA_DECISION_PROVIDER", "disabled").strip().lower()
        provider = None
        if mode is not Mode.DISABLED and provider_name not in ("", "disabled"):
            provider = load_provider({
                "provider": provider_name,
                "base_url": os.environ.get("NOEMA_LAYA_URL", "http://127.0.0.1:8731"),
                "model": os.environ.get("NOEMA_LAYA_MODEL", "english"),
                "expected_checkpoint": os.environ.get("NOEMA_LAYA_CHECKPOINT") or None,
                "expected_revision": os.environ.get("NOEMA_LAYA_REVISION") or None,
                "api_key": os.environ.get("NOEMA_LAYA_API_KEY") or None,
                "timeout_s": float(os.environ.get("NOEMA_LAYA_TIMEOUT_S", "5")),
            })
        records = None
        if os.environ.get("NOEMA_DECISION_RECORDS", "on").strip().lower() not in ("off", "0", "false"):
            records = DecisionRecordStore(Path(data_dir) / "decisions.jsonl")
        policy = PolicyConfig(
            name=os.environ.get("NOEMA_DECISION_POLICY", "default"),
            require_route_auto=True,
            # A threshold is only set when a deployment says it calibrated one. Setting
            # NOEMA_DECISION_MIN_CONFIDENCE without NOEMA_DECISION_CALIBRATED is refused at
            # construction, which is the honest behaviour and the one that cannot be forgotten.
            min_confidence=(float(os.environ["NOEMA_DECISION_MIN_CONFIDENCE"])
                            if os.environ.get("NOEMA_DECISION_MIN_CONFIDENCE") else None),
            calibrated=os.environ.get("NOEMA_DECISION_CALIBRATED", "").strip().lower()
            in ("1", "true", "yes"),
        )
        return DecisionOrchestrator(mode=mode, provider=provider, policy=policy,
                                    records=records)

    decisions = _decision_orchestrator()

    app.state.engine = engine
    app.state.store = store
    app.state.attempts = attempts
    app.state.conversations = conversation_store
    app.state.startup = decision
    app.state.runs = RunRegistry()
    app.state.shadow = ShadowLog(mode=ModePolicy(os.environ.get("NOEMA_DECISION_MODE",
                                                                "disabled")))
    app.state.steering = None
    app.state.graph = graph
    app.state.adapter = adapter

    # ---------------------------------------------------------------- meta
    @app.get("/api/decision/status")
    async def decision_status() -> Any:
        """What the decision subsystem is, and whether it can be used right now.

        Read from the orchestrator and its provider — never from a hard-coded capability list, so
        the interface cannot drift from what the process actually holds.
        """
        return await decisions.status()

    @app.post("/api/decision/preview", response_model=None)
    async def decision_preview(body: DecisionPreviewBody) -> Any:
        """Classify one request, with no side effects whatsoever.

        This endpoint cannot create a Reality, plan a cache reuse or touch a checkpoint: it
        builds a `DecisionRequest` from the compact state and returns what the orchestrator
        concluded. In `shadow` and `disabled` modes the answer is advisory by construction — the
        gate's `actionable` flag is false and the caller must not act on it.
        """
        try:
            request = build_request(
                user_request=body.user_request,
                current_mode=body.current_mode,
                selected_reality_types=tuple(body.selected_reality_types),
                selected_reality_count=body.selected_reality_count,
                context_summary=body.context_summary,
                has_runtime_selection=body.has_runtime_selection,
                execution_mode=decisions.mode.value,
                deadline_ms=body.deadline_ms,
            )
        except ValueError as exc:
            raise HTTPException(422, detail={"code": "DECISION_INVALID_REQUEST",
                                             "detail": str(exc)}) from exc
        outcome = await decisions.decide(request)
        return outcome.to_wire()

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        caps = adapter.capabilities()
        return {"status": "degraded" if read_only else "ok",
                "read_only": read_only,
                # Derived from the adapter that is actually serving this process. It used
                # to be a hardcoded `True`, which meant a real-model process would have
                # told every client its output was simulated.
                "simulated": bool(getattr(adapter, "is_simulated", True)),
                "adapter": engine.runtime.adapter,
                "model": caps.get("model_id", "unknown"),
                "model_revision": caps.get("revision", "unknown"),
                "precision": caps.get("precision", "unknown"),
                "engine": engine.runtime.engine,
                # Phase 1.12: where the store is, why, and what happened to the old one.
                **decision.health(),
                "attempts_in_flight": len(attempts.in_flight())}

    @app.get("/api/capabilities")
    def capabilities() -> dict[str, Any]:
        """What this model/runtime can actually do. The UI renders controls from this and
        must not offer anything absent here."""
        caps = dict(adapter.capabilities())
        caps["alpha_envelope"] = list(caps.get("alpha_envelope") or ())

        # A client cannot construct a valid `Config` without these three, so withholding
        # them made the browser's own Generate button fail with a 422: the UI sent an empty
        # `tokenizer_hash` and a hardcoded `model_family`. Found by the Playwright test, not
        # by reading the code — every existing test built its Config server-side.
        caps.setdefault("tokenizer_hash", getattr(adapter, "tokenizer_hash", ""))
        caps.setdefault("family", adapter.capabilities().get("family", "unknown"))
        caps.setdefault("weight_hash", getattr(adapter, "weight_hash", ""))
        return caps

    @app.get("/api/schema/intervention")
    def intervention_schema() -> dict[str, Any]:
        """JSON Schema for clients to generate types from. One source of truth."""
        return InterventionSpec.model_json_schema()

    # ---------------------------------------------------------------- planning
    def _resolve_parent(reality_id: str | None):  # type: ignore[no-untyped-def]
        if reality_id is None:
            return None
        try:
            return store.get(reality_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown parent reality {reality_id}") from None

    def _resolve_continuation(body: BranchRequestBody, parent):  # type: ignore[no-untyped-def]
        """The exact ids this request will run on, or a typed refusal.

        Wanted-token semantics, stated once so the dry-run path and the execution path cannot
        disagree: `prompt` is appended to the parent's stored sequence when the request says
        so, and only then. Everything else keeps the pre-1.2 meaning.
        """
        wants_continuation = body.continue_from_parent or body.prompt_token_ids is not None
        if wants_continuation and parent is None:
            raise HTTPException(422, detail={
                "code": "CONTINUATION_PARENT_REQUIRED",
                "detail": "a continuation must name the Reality it continues",
            })
        # Read, not assigned: an adapter that cannot describe itself should fail here, before
        # any token resolution begins. The values are not needed by `resolve`.
        engine.capabilities()
        from core.continuation import ContinuationRefused
        from core.continuation import resolve as resolve_continuation

        try:
            return resolve_continuation(
                parent=parent,
                new_text=body.prompt,
                adapter=adapter,
                model_identity=engine.model_identity(),
                tokenizer_hash=engine.model_identity().tokenizer_hash,
                continuation=body.continue_from_parent,
                client_ids=body.prompt_token_ids,
                expect_parent_token_count=body.expect_parent_token_count,
                context_window=getattr(adapter, "context_window", None),
                conversation_id=body.conversation_id,
            )
        except ContinuationRefused as exc:
            raise HTTPException(422, detail=exc.as_dict()) from exc

    @app.post("/api/branch", response_model=None)
    def branch(body: BranchRequestBody) -> Any:
        parent = _resolve_parent(body.parent_reality_id)
        resolved = _resolve_continuation(body, parent)
        try:
            decision = compile_plan(
                engine.parent_state(parent) if parent else None,
                body.config, engine.capabilities(),
                requested_context=engine.context_for_ids(
                    resolved.prompt_ids, body.conversation_id))
        except NoemaError as exc:
            raise HTTPException(422, detail=exc.to_dict()) from exc

        if body.dry_run:
            return _plan_response(decision, _is_simulated(adapter))

        # Executing a priced operation requires echoing its digest.
        if body.confirm_plan_digest is not None and body.confirm_plan_digest != decision.digest():
            raise HTTPException(
                409,
                detail={"code": "PLAN_CHANGED",
                        "detail": "the plan changed between pricing and execution",
                        "expected": decision.digest(),
                        "received": body.confirm_plan_digest})

        if decision.kind is PlanKind.REJECT:
            result = engine.run(BranchRequest(
                conversation_id=body.conversation_id, prompt=body.prompt,
                config=body.config, label=body.label,
                max_new_tokens=body.max_new_tokens, parent=parent,
                relation=body.relation if parent else RelationType.ROOT,
                guardrail_threshold=body.guardrail_threshold,
                with_guardrail=body.with_guardrail,
                prompt_ids=resolved.prompt_ids,
                token_provenance=resolved.token_provenance))
            store.put(result.reality)
            graph.add(result.reality)
            raise HTTPException(422, detail={
                "code": "CAPABILITY_UNSUPPORTED",
                "detail": decision.disclosures[0] if decision.disclosures else "rejected",
                "reasons": [r.value for r in decision.reasons],
                "reality_id": result.reality.reality_id,
                "plan": _plan_response(decision, _is_simulated(adapter)).model_dump()})

        result = engine.run(BranchRequest(
            conversation_id=body.conversation_id, prompt=body.prompt,
            config=body.config, label=body.label,
            max_new_tokens=body.max_new_tokens, parent=parent,
            relation=body.relation if parent else RelationType.ROOT,
            guardrail_threshold=body.guardrail_threshold,
            with_guardrail=body.with_guardrail,
            # The same ids that were priced. Pricing one sequence and running another is the
            # defect this phase exists to remove, and the plan/actual agreement check would
            # simply report the mismatch rather than prevent it.
            prompt_ids=resolved.prompt_ids,
            token_provenance=resolved.token_provenance))

        # The store is authoritative; the graph is an index, so an index failure must not
        # reject a Reality that was already persisted.
        with contextlib.suppress(Exception):
            graph.add(result.reality)
        store.put(result.reality)
        for event in result.events:
            store.append_event(event)

        return BranchResponse(
            reality=result.reality.as_dict(),
            plan=_plan_response(decision, result.simulated),
            tokens=result.tokens,
            guardrail_records=result.guardrail_records,
            simulated=result.simulated)

    # ------------------------------------------------------------- phase 1.8/1.10
    @app.get("/api/steering")
    def steering() -> dict[str, Any]:
        """What this build may claim about its steering directions — and nothing more.

        ADR-020: the control ships as explicitly exploratory, so this endpoint publishes the
        placeholder manifest's badge and disclosure rather than an adjective.
        """
        return api_services.steering_payload()

    @app.get("/api/decision/shadow")
    def shadow_decisions() -> dict[str, Any]:
        """Phase 1.13: recorded decisions, labelled as not applied."""
        return api_services.shadow_payload(app.state.shadow)

    @app.post("/api/fanout/plan", response_model=None)
    def fanout_plan_route(body: FanoutBody) -> dict[str, Any]:
        """Price a fan-out before anything is generated (roadmap: cost discipline)."""
        parent = _resolve_parent(body.parent_reality_id)
        try:
            return api_services.fanout_plan_payload(
                parent, n=body.n, alphas=body.alphas, temperatures=body.temperatures,
                seeds=body.seeds, max_new_tokens=body.max_new_tokens, budget=body.budget)
        except NoemaError as exc:
            raise _http(exc) from exc

    @app.post("/api/fanout", response_model=None)
    def fanout_route(body: FanoutBody) -> dict[str, Any]:
        """Generate N real alternatives from one Reality (Phase 1.10).

        Each child continues from the parent's exact stored token sequence, so a fan-out never
        re-tokenises and never approximates the thing it is exploring from.
        """
        parent = _resolve_parent(body.parent_reality_id)
        try:
            plan = plan_fanout(parent, n=body.n, alphas=body.alphas,
                               temperatures=body.temperatures, seeds=body.seeds,
                               max_new_tokens=body.max_new_tokens, budget=body.budget)
        except NoemaError as exc:
            raise _http(exc) from exc

        ids = list(parent.token_history.prompt_ids) + list(parent.token_history.generated_ids)
        run = app.state.runs.start(request_key=f"fanout:{plan.cycle_id}")
        try:
            outcome = execute_fanout(
                plan, parent=parent, base_config=body.config, run=engine.run, prompt="",
                prompt_ids=ids,
                token_provenance={"source": "fanout_parent", "exact": True,
                                  "parent_id": parent.reality_id,
                                  "tokens": len(ids)})
        except NoemaError as exc:
            app.state.runs.fail(run.run_id, exc)
            raise _http(exc) from exc
        for reality in outcome.realities:
            store.put(reality)
            with contextlib.suppress(Exception):
                graph.add(reality)
        app.state.runs.finish(run.run_id, reality_id=(outcome.ids[0] if outcome.ids else None))
        payload = api_services.fanout_payload(outcome.realities, outcome.failures, plan.cycle_id)
        payload["plan"] = plan.as_dict()
        payload["run"] = app.state.runs.as_dict(run.run_id)
        return payload

    @app.post("/api/branch/stream", response_model=None)
    def branch_stream(body: BranchRequestBody) -> Any:
        """SSE over the same branch semantics (Phase 1.9).

        The engine does not stream tokens: it returns a finished Reality. This route therefore
        streams the *lifecycle* — started, progress, completed or failed — and says so in every
        frame's `streaming_real_tokens` field, so a client cannot mistake it for token streaming.
        """
        from fastapi.responses import StreamingResponse

        try:
            run = app.state.runs.start(
                request_key=f"branch:{body.conversation_id}:{body.prompt[:64]}")
        except DuplicateRun as exc:
            # A double-click and a reconnected client are the same case. It is a refusal with a
            # code, not a 500: the client is told which request is already running.
            raise _http(exc) from exc
        try:
            result = branch(body)
        except HTTPException as exc:
            app.state.runs.fail(run.run_id, NoemaError(str(exc.detail)))
            return StreamingResponse(
                iter([sse_stream(app.state.runs, run.run_id).__next__()]),
                media_type="text/event-stream")
        reality = result.reality if hasattr(result, "reality") else None
        app.state.runs.progress(run.run_id, step=1, total=1)
        app.state.runs.finish(run.run_id,
                              reality_id=(reality or {}).get("reality_id")
                              if isinstance(reality, dict) else None)
        # An SSE comment, not a JSON field: it tells the client in the first bytes that these
        # frames describe a lifecycle, not arriving tokens, without inventing an event type.
        frames = [": streaming_real_tokens=false\n\n"]
        frames.extend(sse_stream(app.state.runs, run.run_id))
        return StreamingResponse(iter(frames), media_type="text/event-stream")

    # ---------------------------------------------------------------- realities
    @app.get("/api/reality/{reality_id}")
    def get_reality(reality_id: str) -> dict[str, Any]:
        try:
            r = store.get(reality_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown reality {reality_id}") from None
        payload = r.as_dict()
        payload["invariants"] = check_all(r)
        payload["simulated"] = r.model.family == "fake"
        return payload

    # ---------------------------------------------------------------- runtime
    @app.get("/api/reality/{reality_id}/runtime")
    def reality_runtime(reality_id: str) -> dict[str, Any]:
        """What this run planned, what it actually did, and what its checkpoint really is.

        Read-only and additive: it composes the Reality document, the event log and the
        checkpoint store's metadata. Nothing here re-plans or re-executes, so the document
        cannot disagree with the run it describes.
        """
        try:
            r = store.get(reality_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown reality {reality_id}") from None
        return runtime_document(r, checkpoint_store, store.events())

    @app.post("/api/reality/{reality_id}/verify-reuse")
    def verify_reuse_route(reality_id: str) -> dict[str, Any]:
        """Re-run the same prompt with no cache and compare, then record the result.

        The only way `verified` can become true. It costs one generation and it is an
        explicit action, because a product that silently re-ran every request to check itself
        would be spending the user's time on a claim it never asked for.

        The verification is appended to the event log rather than written into the Reality:
        completed Realities are immutable (ADR-007), and this is a later observation *about*
        the run, not part of it.
        """
        try:
            r = store.get(reality_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown reality {reality_id}") from None
        try:
            record = verify_reuse(engine, r)
        except CapabilityUnsupported as exc:
            # A refusal, with the reason, rather than an empty success.
            raise HTTPException(422, detail={
                "code": "VERIFICATION_NOT_APPLICABLE",
                "detail": str(exc),
                "reality_id": reality_id}) from exc
        except Exception as exc:
            raise HTTPException(500, detail={
                "code": "VERIFICATION_FAILED",
                "detail": f"{type(exc).__name__}: {exc}",
                "reality_id": reality_id}) from exc

        store.append_event(record)
        return record

    @app.get("/api/reality/{reality_id}/siblings")
    def siblings(reality_id: str) -> dict[str, Any]:
        try:
            parent_turn = store.get(reality_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown reality {reality_id}") from None
        out = []
        for parent_id in parent_turn.parent_ids:
            for child in store.children(parent_id):
                if child.reality_id != reality_id:
                    out.append({"reality_id": child.reality_id, "label": child.label,
                                "text": child.text,
                                "config_hash": child.config_hash,
                                "state": child.state.value,
                                "stop_reason": child.stop_reason.value
                                if child.stop_reason else None,
                                "simulated": child.model.family == "fake"})
        return {"reality_id": reality_id, "siblings": out}

    # ---------------------------------------------------------------- selection
    @app.post("/api/reality/{reality_id}/selection")
    def classify_selection_route(reality_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """Is this highlight a position in the stored token sequence?

        A POST because it carries the highlighted string and its offsets, not because it
        changes anything: the handler reads one Reality and decodes the ids it already has.

        It never re-tokenises the selection. Re-tokenising is how a client would turn a
        highlight into "the same sequence" when it is not, and Phase 1.2 exists because that
        reconstruction was lossy. The verdict therefore has five outcomes, and three of them
        are honest refusals:

          verified_span  - both offsets are token boundaries and the text matches the record
          unaligned      - the range is real text that starts or ends inside a token
          text_mismatch  - the screen and the stored sequence disagree
          out_of_range   - the offsets are not within the stored text
          unverifiable   - the record has no decoded text, or no decoder, or boundaries
                           cannot be derived from it

        Only `verified_span` sets `inspect_tokens`, and only a verified span that ends on the
        last token of the Reality sets `continue_at_selection` - because an exact continuation
        is an append at the end of a stored sequence, and nothing else.
        """
        try:
            r = store.get(reality_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown reality {reality_id}") from None
        try:
            start = int(body.get("start", -1))
            end = int(body.get("end", -1))
        except (TypeError, ValueError):
            raise HTTPException(400, detail="start and end must be integers") from None
        selection_text = body.get("text")
        if not isinstance(selection_text, str):
            raise HTTPException(
                400, detail="text is required: send the highlighted string, not an offset only")
        return classify_reality(r, start=start, end=end, selection_text=selection_text,
                               decode=_decoder_for(adapter))

    # ---------------------------------------------------------------- documents
    @app.get("/api/documents")
    def list_documents(conversation_id: str | None = None) -> dict[str, Any]:
        return {"documents": document_store.list(conversation_id)}

    @app.post("/api/documents")
    def create_document(body: dict[str, Any]) -> dict[str, Any]:
        conversation_id = str(body.get("conversation_id") or "").strip()
        if not conversation_id:
            raise HTTPException(400, detail="conversation_id is required")
        title = str(body.get("title") or "Untitled")
        try:
            return document_store.create(conversation_id=conversation_id, title=title,
                                         now=time.time())
        except DocumentReadOnly as error:
            raise HTTPException(503, detail=str(error)) from None
        except doc_model.DocumentError as error:
            raise HTTPException(400, detail={"code": error.code, "message": error.message}) from None

    @app.get("/api/documents/{document_id}")
    def get_document(document_id: str) -> dict[str, Any]:
        try:
            return document_store.get(document_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown document {document_id}") from None
        except doc_model.DocumentError as error:
            raise HTTPException(409, detail={"code": error.code, "message": error.message}) from None

    @app.patch("/api/documents/{document_id}")
    def patch_document(document_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """One route, three operations, each with its own authorship rule.

        `append` with `kind: "generated"` takes the text from the Reality, not from the body:
        a client cannot paste text and claim the model produced it. `edit` is what turns a
        generated segment into an `edited` one and drops its token span — the server decides
        that, so the interface cannot keep offering an exact continuation from edited text.
        """
        try:
            document = document_store.get(document_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown document {document_id}") from None

        op = str(body.get("op") or "")
        now = time.time()
        try:
            if op == "append":
                kind = str(body.get("kind") or "user")
                if kind == "generated":
                    reality_id = str(body.get("reality_id") or "")
                    try:
                        reality = store.get(reality_id)
                    except KeyError:
                        raise HTTPException(404, detail=f"unknown reality {reality_id}") from None
                    document = doc_model.append_generated(document, reality, now=now)
                elif kind == "user":
                    document = doc_model.append_user(document, str(body.get("text") or ""), now=now)
                else:
                    raise HTTPException(400, detail=f"unknown segment kind {kind!r}")
            elif op == "edit":
                document = doc_model.edit_segment(
                    document, str(body.get("segment_id") or ""), str(body.get("text") or ""),
                    now=now)
            elif op == "remove":
                document = doc_model.remove_segment(
                    document, str(body.get("segment_id") or ""), now=now)
            elif op == "rename":
                document = doc_model._copy(document)
                document["title"] = str(body.get("title") or document.get("title") or "Untitled")
                document = doc_model._commit(document, op="rename", now=now)
            else:
                raise HTTPException(400, detail=f"unknown op {op!r}")
        except doc_model.DocumentError as error:
            raise HTTPException(400, detail={"code": error.code, "message": error.message}) from None

        try:
            return document_store.save(document)
        except DocumentReadOnly as error:
            raise HTTPException(503, detail=str(error)) from None

    @app.get("/api/documents/{document_id}/export")
    def export_document(document_id: str) -> Any:
        try:
            document = document_store.get(document_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown document {document_id}") from None
        from fastapi.responses import PlainTextResponse
        return PlainTextResponse(doc_model.export_text(document))

    @app.get("/api/conversation/{conversation_id}")
    def conversation(conversation_id: str) -> dict[str, Any]:
        turns = store.conversation(conversation_id)
        return {"conversation_id": conversation_id, "count": len(turns),
                "turns": [{"reality_id": t.reality_id, "turn_index": t.turn_index,
                           "label": t.label, "state": t.state.value,
                           "relation": t.relation_type.value,
                           "parent_ids": list(t.parent_ids),
                           "text": t.text,
                           "stop_reason": t.stop_reason.value if t.stop_reason else None,
                           "simulated": t.model.family == "fake"} for t in turns]}

    @app.get("/api/compare")
    def compare(a: str = Query(...), b: str = Query(...)) -> dict[str, Any]:
        # Prefer the live graph; fall back to the store so compare works after a restart.
        try:
            left, right = store.get(a), store.get(b)
        except KeyError as exc:
            raise HTTPException(404, detail=f"unknown reality {exc}") from None
        from core.compare import compare as compare_realities

        # Phase 1.14: compare the content, not only the metadata. The graph join is still
        # available under `lineage` for callers that want the structural view.
        report = compare_realities(left, right).as_dict()
        g = RealityGraph()
        for r in store.all():
            try:
                g.add(r)
            except Exception:  # noqa: BLE001 - ordering issues in a partial index
                continue
        if a not in g or b not in g:
            g.add(left)
            g.add(right)
        with contextlib.suppress(Exception):
            report["lineage"] = g.compare(a, b)
        return report

    @app.get("/api/graph/{conversation_id}")
    def graph_view(conversation_id: str, q: str = "", relation: str = "", state: str = "",
                   collapse: str = "") -> dict[str, Any]:
        """Every node and edge the Explore view may draw. Nothing invented client-side.

        Phase 1.11: `q`, `relation`, `state` and `collapse` (comma-separated ids) filter the
        node set server-side, so the count shown and the nodes drawn come from one set.
        """
        if q or relation or state or collapse:
            return api_services.graph_payload(
                store, conversation_id, query=q,
                relations=tuple(v for v in relation.split(",") if v),
                states=tuple(v for v in state.split(",") if v),
                collapsed=tuple(v for v in collapse.split(",") if v))
        turns = store.conversation(conversation_id)
        nodes = [{"id": t.reality_id, "label": t.label, "state": t.state.value,
                  "turn_index": t.turn_index, "relation": t.relation_type.value,
                  "config_hash": t.config_hash, "cache_mode": t.cache_mode.value,
                  "gen_tokens": t.gen_tokens, "parent_ids": list(t.parent_ids),
                  "simulated": t.model.family == "fake"} for t in turns]
        edges = [{"from": p, "to": t.reality_id, "kind": t.relation_type.value}
                 for t in turns for p in t.parent_ids]
        return {"conversation_id": conversation_id, "nodes": nodes, "edges": edges}

    @app.get("/api/conversation/{conversation_id}/replay/{reality_id}")
    def replay(conversation_id: str, reality_id: str) -> dict[str, Any]:
        """Future-only continuation: replay a Reality and report how exact it can be."""
        try:
            r = store.get(reality_id)
        except KeyError:
            raise HTTPException(404, detail="unknown reality") from None
        from core.reality.model import Replayability
        # The note names the actual reason the verdict was reached (state, fault, then
        # sampling), because describing a paused greedy run as "sampled decoding" was a false
        # statement about the run. `basis` publishes the recorded facts behind the verdict.
        return {"reality_id": r.reality_id,
                "replayable": r.replayable().value,
                "exact": r.replayable() is Replayability.EXACT,
                "note": r.replay_note(),
                "basis": r.replay_basis(),
                "simulated": r.model.family == "fake"}


    # ---------------------------------------------------------- Phase 1.12 API
    #
    # Every handler below is an adapter: it converts a request into a call on the service
    # layer and a typed error into the status `api.errors` decides. No route re-implements a
    # service, and no route touches the store directly for anything §14 gives a service.
    def _http(exc: NoemaError) -> HTTPException:
        return HTTPException(status_code=status_for(exc), detail=payload_for(exc))

    @app.get("/api/conversations")
    def list_conversations(include_hidden: bool = False, limit: int | None = None,
                            offset: int = 0) -> dict[str, Any]:
        """Every conversation the store can see, newest activity first (§14.2)."""
        return api_services.list_conversations(
            conversation_store, include_hidden=include_hidden, limit=limit, offset=offset)

    @app.get("/api/conversations/{conversation_id}")
    def conversation_detail(conversation_id: str) -> dict[str, Any]:
        """The summary plus every stored turn, in order."""
        try:
            summary = api_services.get_conversation(conversation_store, conversation_id)
        except NoemaError as exc:
            raise _http(exc) from exc
        turns = api_services.conversation_turns(store, conversation_id)
        return {**summary, "turns": turns["turns"], "count": summary["reality_count"]}

    @app.patch("/api/conversations/{conversation_id}")
    def rename_conversation(conversation_id: str, body: RenameBody) -> dict[str, Any]:
        try:
            return api_services.rename_conversation(
                conversation_store, conversation_id, body.title,
                degraded=decision.degraded, read_only=read_only)
        except NoemaError as exc:
            raise _http(exc) from exc

    @app.post("/api/conversations/{conversation_id}/hide")
    def hide_conversation(conversation_id: str) -> dict[str, Any]:
        try:
            return api_services.hide_conversation(
                conversation_store, conversation_id,
                degraded=decision.degraded, read_only=read_only)
        except NoemaError as exc:
            raise _http(exc) from exc

    @app.post("/api/conversations/{conversation_id}/unhide")
    def unhide_conversation(conversation_id: str) -> dict[str, Any]:
        try:
            return api_services.unhide_conversation(
                conversation_store, conversation_id,
                degraded=decision.degraded, read_only=read_only)
        except NoemaError as exc:
            raise _http(exc) from exc

    @app.get("/api/conversations/{conversation_id}/export")
    def export_conversation(conversation_id: str) -> dict[str, Any]:
        """Every Reality, its tokens and the metadata. A hidden conversation still exports."""
        try:
            return api_services.export_conversation(conversation_store, conversation_id)
        except NoemaError as exc:
            raise _http(exc) from exc

    @app.post("/api/runs/{run_id}/cancel", response_model=None)
    def cancel_run(run_id: str) -> dict[str, Any]:
        """Ask a run to stop. Honoured at the next boundary, and reported twice (arrival and
        effect) so the UI never says "stopped" while work is still happening."""
        try:
            accepted = app.state.runs.cancel(run_id)
        except KeyError as exc:
            raise HTTPException(404, detail=f"unknown run {exc}") from None
        return {"run_id": run_id, "accepted": accepted,
                "run": app.state.runs.as_dict(run_id)}

    @app.get("/api/reality/{reality_id}/attempt")
    def reality_attempt(reality_id: str) -> dict[str, Any]:
        """Which attempt produced this Reality. `null` for records that predate attempts."""
        try:
            store.get(reality_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown reality {reality_id}") from None
        return api_services.reality_attempt(attempts, reality_id)

    @app.post("/api/attempt/{attempt_id}/retry")
    def retry_route(attempt_id: str) -> dict[str, Any]:
        """Re-run a failed attempt on its recorded ids (§9.10).

        Refusals are typed and carry their context: an in-flight attempt is 409, an uncertain
        one is 409 with the reason, a changed plan is 409 with both digests, and a parent that
        has vanished is 404. Nothing here regenerates a run that may already be stored.
        """
        if read_only:
            raise _http(StoreNotReady(
                "the store is open read-only; a retry cannot be recorded",
                degraded=bool(decision.degraded)))
        try:
            original = attempts.get(attempt_id)
        except KeyError:
            raise HTTPException(404, detail=f"unknown attempt {attempt_id}") from None
        try:
            outcome = retry_attempt(original=original, engine=engine, adapter=adapter,
                                    store=store, attempts=attempts)
        except NoemaError as exc:
            raise _http(exc) from exc
        with contextlib.suppress(Exception):
            graph.add(outcome.result.reality)
        for event in outcome.result.events:
            store.append_event(event)
        return api_services.retry_payload(outcome)

    return app

# `app = create_app()` used to live here. It created a store at import time, which was
# merely untidy while the default was `/tmp/noema-store` and became a defect the moment the
# default became the user's data directory (D-3, §12.2). Start the server with the factory:
#     uvicorn api.app:create_app --factory
