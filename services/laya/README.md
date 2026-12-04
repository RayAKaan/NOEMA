# LAYA decision service

A local, loopback-only decision service for NOEMA. It is used only when
`NOEMA_DECISION_MODE` is not `disabled`; when the mode is disabled nothing here
is started and nothing is imported.

  NOEMA (uvicorn)  --HTTP-->  this process  -->  laya 0.5.6  -->  checkpoint
     127.0.0.1:<noema>          127.0.0.1:8731        (separate venv)

WHY A SEPARATE PROCESS
----------------------
  * LAYA pins torch/transformers and loads weights into its own address
    space; a decision must never be able to take the generation engine down.
  * Its thread pool and memory are bounded independently.
  * Replacing LAYA with another provider touches one adapter, not NOEMA.

WHAT IS PINNED
--------------
  laya      0.5.6      commit 309f865eb2373ffaf1b9e375f30496841492d7b0
  vegaml    0.20.1     (Apache-2.0; the decision engine inside laya)
  fastapi   0.165.0    (the `[serve]` extra; upstream publishes a range, this is a pin)
  uvicorn   0.54.0     (the `[serve]` extra)

  NOT used, NOT installed: `vegaml-learn` (PolyForm Noncommercial).

CHECKPOINT PINS — ONE COMMIT, THREE ALIASES  (corrected in Phase 1.5)
---------------------------------------------------------------------
  `laya.serve` builds its Router from the environment and exposes neither
  `standalone_repos` nor a per-alias revision map, so **every alias loads from
  the bundled repository** and a subfolder, and `LAYA_REVISION` is one commit
  applied to every load:

    alias             loads from                              subfolder
    english           convaiinnovations/laya                   (repo root)
    typed-decisions   convaiinnovations/laya                   typed-decisions
    multilingual      convaiinnovations/laya                   multilingual

    all three pin to convaiinnovations/laya @ 55cf4c4ebb2373…7851

  The standalone repositories (`convaiinnovations/laya-typed-decisions`,
  `convaiinnovations/laya-multilingual`) have their own reviewed SHAs in
  `laya/revisions.py`, and Phase 1.3 recorded those here as if they were what
  the service loads. They are not. Pinning one of them through `LAYA_REVISION`
  would ask the bundle repository for a commit it does not have, and a service
  that had loaded the right weights would report a revision the adapter then
  refused as `wrong_checkpoint`. `environment.json` and
  `experiments/laya/configs/*.json` now carry `served_from` (bundle, subfolder,
  bundle commit) and keep the standalone SHAs as `standalone_repo` with
  `used_by_the_service: false`.

  A deployment that loads the standalone repositories instead must pass the
  matching standalone SHA as `expected_revision`; the check is
  `experiments/laya/verify_preflight.py`, which compares a config against
  upstream's own tables rather than against this file.

QUALIFYING A HOST BEFORE DOWNLOADING ANYTHING
---------------------------------------------
  python3 experiments/laya/verify_host.py --reserve-mb 950 --json host_profile.json

  Reports RAM (including the cgroup ceiling, which is what binds inside a
  container), swap, CPU flags, disk, interpreter, installed packages and whether
  a weight file is already cached, then answers GO / TIGHT / NO-GO per candidate
  against a >= 4 GB free-RAM criterion with headroom. Exit 0 = go, 3 = no.
  Nothing is downloaded, started or imported.

FILES
-----
  start.sh                 preflight + serve on 127.0.0.1, one checkpoint resident
  stop.sh                  stop the pid in laya.pid
  healthcheck.sh           what NOEMA's adapter sees: ready / model_not_loaded /
                           detail_withheld / unauthorized / unreachable
  requirements.lock        exact versions measured on this host
  environment.json         host, versions, checkpoint sizes, revisions, what is null and why
  configuration.example.json   NOEMA's side of the connection

QUICK START (on a host with enough RAM — see the preflight)
----------------------------------------------------------
  python3 -m venv --system-site-packages /home/user/.venv-laya
  /home/user/.venv-laya/bin/pip install -r requirements.lock
  # one-time, with approval:
  HF_HUB_OFFLINE=0 /home/user/.venv-laya/bin/python -c \
    "from huggingface_hub import snapshot_download as d; \
     d('convaiinnovations/laya', revision='55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851')"
  ./start.sh english &
  ./healthcheck.sh                       # ready  loaded=['english'] revisions={...}
  LAYA_ALLOW_DOWNLOAD=0 ...              # after acquisition the runtime is offline

  # NOEMA side
  export NOEMA_DECISION_MODE=shadow
  export NOEMA_DECISION_PROVIDER=laya
  export NOEMA_LAYA_URL=http://127.0.0.1:8731
  export NOEMA_LAYA_MODEL=english
  export NOEMA_LAYA_CHECKPOINT=convaiinnovations/laya
  export NOEMA_LAYA_REVISION=55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851

WHAT THIS HOST CANNOT DO  (measured, see docs/PHASE_1_3_UPSTREAM_AUDIT.md §4)
---------------------------------------------------------------------------
  1 982 MB of RAM, 1 485 MB free, no swap, 2 cores, no GPU.
  The classic checkpoints are 421M parameters and LAYA runs them in fp32 on
  CPU, i.e. ~1.68 GB resident before torch's own ~244 MB. The smallest
  checkpoint (multilingual, 322M) needs ~1.53 GB and does not fit either.

  `start.sh` therefore refuses to start and prints the arithmetic. It does not
  attempt a load that would be OOM-killed, because this project does not retry
  those. Nothing is downloaded on a refusal.

SERVICE STATES NOEMA CAN SEE
----------------------------
  unreachable        no process at the URL
  unauthorized       the service wants a bearer token (LAYA_API_KEY) and did not
                     accept the one sent. On 0.5.6 this arrives as HTTP 200 with
                     the liveness body `{"status": "ok"}` and no `loaded` field
                     (`laya/serve.py::LIVENESS_ONLY`, upstream #812) — a 200 that
                     says nothing about the checkpoint, which is why it is not
                     read as ready (Phase 1.5 correction).
  unrecognised_health  a 200 whose body has no `loaded` field and no `status: ok`
  model_not_loaded   service up, no checkpoint resident
  wrong_checkpoint   serving a different checkpoint, or a revision that does not
                     match NOEMA_LAYA_REVISION
  ready              resident, pinned revision matches

  "model loading" is not observable from outside — the service answers /health
  only when it can serve — so it is never claimed.

WIRE CONTRACT (laya 0.5.6, read from laya/serve.py, not from a README)
----------------------------------------------------------------------
  POST /v1/systemone
    {"state": {...}, "questions": {...}, "model": "english"}
  -> {"model": "english",
      "answers": {"interaction_intent": {"type": "choice", "choice": "...",
                   "confidence": 0.9,          <- 1 - H(p)/log(k), NOT calibrated
                   "answer_confidence": 0.9,   <- max(p), the calibrated quantity
                   "action": {...},
                   "probabilities": {...}}},
      "usage": {"input_tokens": N, "output_tokens": 0, "state_tokens": N,
                "state_tokens_used": N, "state_tokens_dropped": 0,
                "truncated": false},
      "routing": {...}}
  GET /health
  -> {"status": "ok", "loaded": ["english"], "revisions": {"english": "<sha>"},
      "device": "cpu", "device_is_preference": false,
      "checkpoint_devices": {...}, "cpu_fallbacks": {...}}

  There is no `version` field on the wire: NOEMA records the pinned release
  (`LAYA_RELEASE = "0.5.6"`) as `provider_version`, because "" names nothing.

  Two confidences come back and they are not the same number:
  `answer_confidence` is `max(p)` — temperature scaling fits it and upstream's
  abstention gate thresholds it — while `confidence` is normalised entropy, of
  which upstream's own docstring says it "is not what temperature scaling fits
  and not what the reported ECE measures" (`laya/common.py`). The adapter
  carries `answer_confidence` when it is present and warns
  `confidence_is_entropy_confidence_not_max_probability` when it is not.

  `abstain`, `unbound`, `prediction_set` and `route` exist only on the Vega
  engine; the classic checkpoints do not send them, and NOEMA records their
  absence rather than substituting false.

HOW THIS CONTRACT WAS VERIFIED (Phase 1.5)
------------------------------------------
  Read from source in Phase 1.3; *executed* in Phase 1.5.
  `laya.serve.create_app(router=...)` accepts an injected router, so
  `experiments/laya/stub_service.py` seats a fake checkpoint in a real
  `laya.router.Router` and serves the real FastAPI app on a loopback socket.
  `tests/decision/integration/test_laya_wire_contract.py` then points the real
  adapter at it: routes, auth, size limits, JEV projection, `Server-Timing`,
  truncation reporting and the 503 admission gate are upstream's own code, not
  a stub's restatement of a reading. No weights are involved.
