# Phase 1.5 — the LAYA adapter audited against the pinned release

**Status:** complete. Seven findings, six fixed and one recorded as an open item with no code change.
Nothing was downloaded, nothing was loaded, and **no LAYA number exists** — the audit changed what
would be measured, not what has been.

The Phase 1.3 audit read `laya/serve.py` of 0.5.6 and wrote the adapter from that reading. This phase
does something a reading cannot do: it runs **the pinned release's own server code** under the
adapter, with a fake checkpoint in place of the weights. `laya.serve.create_app(router=...)` accepts
an injected router, so the real FastAPI app — real routes, request validation, size and surrogate
limits, the auth check, the JEV projection, the `Server-Timing` header, the 503 admission gate —
is served on a loopback socket by `experiments/laya/stub_service.py`, and the real adapter is
pointed at it.

`tests/decision/integration/test_laya_wire_contract.py` (11 tests) is that comparison. Every
assertion below is checked by one of them.

---

## 1. What the executed contract says

| item | 0.5.6, as executed | adapter | verdict |
|---|---|---|---|
| decision route | `POST /v1/systemone`, body must hold `questions` | sends `state`, `questions`, `model` | agrees |
| body it would also accept | `max_len`, `head_max_len`, `task`, `lang`, `lang_guess`, `min_confidence` | none sent | agrees — the server default is the checkpoint's own context |
| response | `{model, answers, usage, routing}` | reads `model`, `answers`, `usage` | agrees |
| answer (`choice`) | `type`, `choice`, `probabilities`, `confidence`, `answer_confidence`, `action` | reads all but `action` | agrees (see finding 7) |
| `usage` | `input_tokens`, `output_tokens`, `state_tokens`, `state_tokens_used`, `state_tokens_dropped`, `truncated` | reads `truncated` and `state_tokens_dropped` | agrees |
| limits | 64 questions, 50 000 state chars, 100 choice options | 1 question, 11 options | agrees, far inside |
| health | `status`, `loaded`, `revisions`, `device`, `device_is_preference`, `checkpoint_devices`, `cpu_fallbacks` | reads `loaded`, `revisions`; `device` is ignored | agrees |
| `revisions` keys | the model **alias** (`english`), not the repo id | `_revision_for` matches alias and repo id | agrees |
| unauthorised `/health` | **200** with `{"status": "ok"}` and nothing else | treated it as ready (finding 2) | **was wrong** |
| unauthorised `/v1/systemone` | **401** | mapped to `unavailable` | agrees |
| overload | **503** `server busy` with `Retry-After` | mapped to `unavailable` | agrees |
| rejected body | **422** | mapped to `invalid_response` | agrees |
| latency header | `Server-Timing: inference;dur=…` | not read | recorded as available, not used |
| `version` on the wire | **absent** | `provider_version` was `""` (finding 3) | **was wrong** |

Nothing else disagreed. The 1.3 reading was accurate on every structural point; the failures are in
the two places where the release's *behaviour* (rather than its shape) is not what a reading of the
happy path suggests.

---

## 2. Finding 1 — the checkpoint pin scheme named the wrong repositories (high)

`laya.serve` builds its router with `Router(device=…, auto_task_detection=…, max_loaded=…,
default=…, models=…)` (`laya/serve.py::_router_from_env`). It exposes **neither** `standalone_repos`
**nor** the per-alias `revisions` map that `Router.__init__` accepts. Without `standalone_repos`,
every alias resolves through `laya/router.py::DEFAULT_MODELS` to the **bundled** repository plus a
subfolder, and without `revisions`, `LAYA_REVISION` is one commit applied to every load.

So a service can serve exactly one revision of one repository:

| alias | repository the service loads | subfolder | pinnable commit |
|---|---|---|---|
| `english` | `convaiinnovations/laya` | — | `55cf4c4e…7851` |
| `typed-decisions` | `convaiinnovations/laya` | `typed-decisions` | `55cf4c4e…7851` |
| `multilingual` | `convaiinnovations/laya` | `multilingual` | `55cf4c4e…7851` |

Phase 1.3 recorded `convaiinnovations/laya-typed-decisions @ 1a793eb5…` and
`convaiinnovations/laya-multilingual @ e4e9ddf2…` as the served checkpoints. Those are the
*standalone* repositories' reviewed SHAs — real upstream pins, for repositories this service does not
load. The failure would have been quiet and expensive:

* pinning `e4e9ddf2…` in `LAYA_REVISION` asks the bundle repo for a commit it does not have, so the
  multilingual candidate fails at load;
* if the weights were already cached and the pin was ignored, `/health` reports the **bundle** commit,
  the adapter compares it with the expected standalone SHA, and a correctly loaded checkpoint is
  refused as `wrong_checkpoint` — with the obvious "fix" being to weaken the check that exists to
  stop a wrong checkpoint being used.

**Fixed:** `services/laya/environment.json` and all three candidate configs now carry
`served_from {repo, subfolder, revision}` and keep the standalone pins as `standalone_repo` with
`used_by_the_service: false`; `services/laya/README.md` states the one-commit rule.
`experiments/laya/verify_preflight.py` checks each config against `laya.router.DEFAULT_MODELS` and
`laya.revisions.PINNED_REVISIONS` themselves, so this cannot drift back. A deployment that loads the
standalone repositories instead passes that repository's own SHA as `expected_revision`, and the
preflight distinguishes the two cases rather than guessing.

## 3. Finding 2 — a key-locked service was reported ready (medium, silent)

`laya/serve.py` defines `LIVENESS_ONLY = {"status": "ok"}` and returns it for `/health` when the
caller does not carry the configured bearer (upstream #812, so that container health probes keep
working without a credential). It is a **200**, and it has no `loaded` field at all.

The adapter's `health()` read `payload.get("loaded")`, found `None`, skipped the "is the checkpoint
resident" and "is it the one I asked for" checks, and returned `ready=True` with the detail
*"(revision not reported by the service)"*. A decision could then be made against a service that had
never said which checkpoint it held — the exact failure the pin exists to prevent — while the run
looked healthy in the interface.

**Fixed:** a health body with neither `loaded` nor `revisions` is now `unauthorized`, with a detail
that distinguishes "NOEMA sent no token" from "the service rejected it"; a 200 with any other shape is
`unrecognised_health`. Both are `ready=False`. The 401 branch is kept: it is what `/v1/systemone`
does, and a proxy in front of the service may copy it.

`services/laya/healthcheck.sh` had the same bug in shell form — it printed `model_not_loaded` for a
withheld detail, sending an operator to look at the wrong thing. It now prints
`detail_withheld` / `unrecognized` / `unauthorized` / `model_not_loaded` / `ready`, and sends
`LAYA_API_KEY` when it is set.

## 4. Finding 3 — `provider_version` was always the empty string (low, recorded everywhere)

`_systemone_inner` returns the Jev payload and nothing else; the release's own comment says *"Laya's
result is already Jev-shaped: `{model, answers, usage, routing}`"*. There is no `version` field, so
`str(payload.get("version") or "")` was `""` on every real decision — and that string is what
`DecisionResult.to_wire()` writes into every stored result and every decision record.

**Fixed:** `LAYA_RELEASE = "0.5.6"` is now a module constant, reused by `capabilities()`, and
`provider_version` falls back to it. A result that cannot name what produced it is not evidence.

## 5. Finding 4 — the dependency lock was not a lock (low)

`layav==0.5.6`, `vegaml==0.20.1` and `cryptography==50.0.2` were pinned; `fastapi` and `uvicorn` were
copied from upstream's range (`>=0.110.0`, `>=0.27.0`). Two machines could install different servers
from the same lock file.

**Fixed:** both are pinned to the versions this phase verified the app under (`0.165.0`, `0.54.0`),
with a note that upstream publishes ranges. `python-multipart` is in the extra and is not installed:
no route here takes a form body.

Also recorded: the workspace's `.venv-laya` no longer has an interpreter symlink in `bin/`
(the site-packages survive; the venv does not run), so the pinned environment is reconstructible but
not currently executable here. `start.sh` already refuses with the two commands that rebuild it, and
`LAYA_PYTHON` overrides the path. This is a property of the snapshot, not of the release.

## 6. Finding 5 — `answer_confidence` vs `confidence` (medium, no code changed until now)

A 0.5.6 choice answer carries **two** confidences:

* `answer_confidence` = `max(p)` — "the quantity temperature scaling fits, the quantity every
  calibration figure in this repository is computed on, and the quantity the `min_confidence` gate is
  defined against" (`laya/confidence.py::answer_confidence_value`);
* `confidence` = `1 − H(p)/log(k)` — normalised entropy, of which `laya/common.py` says outright:
  *"Useful, but not calibrated: it is not what temperature scaling fits and not what the reported ECE
  measures."*

The adapter mapped the second into `Decision.confidence`, and `experiments/laya/evaluation.py`
computes `brier` and `ece` from that field. So a LAYA run's calibration numbers would have been the
calibration of entropy concentration — not comparable with upstream's published ECE, and not the
number a `min_confidence` threshold means.

**Fixed:** the adapter carries `answer_confidence` when present, falls back to `confidence` when not,
and names the fallback in a warning (`confidence_is_entropy_confidence_not_max_probability`). Brier
still uses the full distribution, which is unchanged either way.

## 7. Open item — `Server-Timing` is available and unused (no change)

Every decision response carries `Server-Timing: inference;dur=…`, the server's own measurement of the
forward pass. The adapter measures wall-clock around the POST, which includes HTTP, JSON and the
adapter's own parsing — about **1.6–2.4 ms p50–p95** beyond the server, measured in this phase against
a stub with a 5 ms synthetic delay (p50 6.64 ms, p95 7.37 ms).

That overhead is the honest number for "what NOEMA pays", and it is recorded, so nothing is fixed
here. On the execution host, `experiments/laya/measure_service.py` reports end-to-end latency; if a
future task needs the model's own time separated from the transport's, `Server-Timing` is where to
read it and this note is why it is not read today.

---

## 8. What this audit does not establish

* **Nothing about accuracy.** No weights, no checkpoint, no LAYA number. The stub answers a fixed
  label; every accuracy produced against it is a property of the stub.
* **Nothing about performance.** The stub's latency is synthetic. The scale of a real decision is
  an open question that a host with ~1.9 GB of free RAM can close in one command
  (`docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md`).
* **Nothing about the Vega engine.** `abstain`, `unbound`, `prediction_set` and `route` are Vega
  fields; this adapter does not select Vega, and the audit did not exercise it. The adapter's
  handling of their absence is tested, which is the part NOEMA depends on.

## 9. Where the checks live

| artefact | what it establishes |
|---|---|
| `experiments/laya/stub_service.py` | a fake checkpoint inside the real app: `choice`, `truncate`, `abstain`, `empty`, `busy`, `--delay-ms`, `--api-key`, `--oracle` |
| `tests/decision/integration/test_laya_wire_contract.py` | 11 tests: routes, health, auth in both directions, truncation, version, both confidences, client lifecycle |
| `tests/decision/integration/test_laya_rehearsal.py` | 6 tests: the whole chain (config → adapter → server → gate → metrics → schema) with no weights |
| `experiments/laya/configs/*.json` | the three candidates and the hybrid, with `served_from` pins |
| `experiments/laya/verify_preflight.py` | configs against upstream's tables, lock against installed, results against the schema |
