# Phase 1.5 — execution readiness and host verification

**Verdict: no suitable host is available, so nothing was downloaded and LAYA evaluation cannot
proceed yet.** The only machine reachable from this workspace is a 2 GB, 2-vCPU VM whose total RAM is
below the acceptance criterion's floor; it is short of the *smallest* candidate by ~104 MB and of the
largest by ~493 MB, has no swap, and cannot be idled into qualifying. Everything else — the
evaluation harness, the three candidate configurations, the pins and the exact download sizes — is in
place and verified, so the phase is one host and one approval away from running.

Prepared under the standing constraints: no cloud, no rented GPU, no paid compute, no external
inference API, no ONNX, no quantisation, no suggestion mode, no automatic routing, and **no weight
downloaded**.

---

## 1. The hardware assessment

Measured on the only host this workspace can inspect (`experiments/laya/verify_host.py`, full output in
§3). It is an ephemeral sandbox VM, not the user's machine.

| property | measured | asks for | verdict |
|---|---|---|---|
| RAM (total) | **1 982 MB** | ≥ 4 096 MB free | **fails the criterion outright** |
| RAM (available) | **1 456–1 467 MB** | ≥ 4 096 MB | 2 630 MB short of the floor |
| cgroup v2 ceiling | limit **1 854.8 MB**, used ~330 MB, free ~1 522 MB | — | the *binding* limit inside the group |
| swap | **0 MB** (no device) | cushion only | no cushion at all |
| CPU | Intel Xeon @ 2.60 GHz, **2 vCPU**, avx/avx2/avx512f/f16c/fma | 2 cores minimum | passes, and AVX-512 is present |
| disk | **20 460 MB free** on `/` (25 GB total); `/tmp` 943 MB tmpfs | ~2 GB | passes, 10× over |
| kernel / arch | 6.1.189+ / x86_64 | any Linux | passes |
| GPU | none | not needed | passes — the phase is CPU-only by constraint |

The memory ceiling is the blocker, and it is a *hard* one rather than a matter of tidiness:

* the VM's **total** RAM is 1 982 MB, so no amount of closing applications reaches 4 GB;
* the cgroup allows 1 854.8 MB for this whole group, so even an otherwise-idle group leaves ~1.85 GB
  for a checkpoint that needs 1 560 MB plus its runtime, page cache for a 650 MB weight file and the
  measuring process — i.e. rail-thin at best, OOM-killed at realistic use;
* there is **no swap**, so the kernel's only option at the wall is the OOM killer. `start.sh` refusing
  rather than half-starting is the right behaviour and this is why.

### Candidate arithmetic against this host

| candidate | fp32 weights | needs (weights + 260 MB runtime) | available | verdict | margin |
|---|---|---|---|---|---|
| `multilingual` (322M mmBERT) | 1 300 MB | 1 560 MB | 1 467 MB | **NO-GO** | short by 104 MB |
| `english` (421M ModernBERT) | 1 700 MB | 1 960 MB | 1 467 MB | **NO-GO** | short by 493 MB |
| `typed-decisions` (421M) | 1 700 MB | 1 960 MB | 1 467 MB | **NO-GO** | short by 493 MB |
| any candidate **+ GPT-2 + NOEMA** (`--reserve-mb 950`) | +950 MB | 2 510–2 910 MB | 1 464 MB | **NO-GO** | short by 1 046–1 446 MB |

`multilingual` missing by 104 MB is the closest thing to a near pass on this machine, and it is still a
no: the 1 560 MB need is for weights and runtime alone, against a hard group ceiling of 1 854.8 MB that
must also hold the page cache of a 678 MB download.

## 2. The exact blockers

Each is stated with what clears it, because "not enough RAM" is not actionable on its own.

| # | blocker | exact statement | what clears it |
|---|---|---|---|
| **B1** | **host RAM** | total 1 982 MB, available ~1 460 MB, against a 4 096 MB criterion and a 1 560 MB minimum need | a local machine with ≥ 4 GB free (≥ 8 GB for the concurrent GPT-2 row) |
| **B2** | **no swap** | `SwapTotal: 0`, and cgroup `memory.swap.max` is unlimited but there is no device | either more RAM (preferred) or a swap file — with the caveat that a swapping fp32 encoder makes p95 latency a measurement of the swap device |
| **B3** | **no approval for the weights** | nothing downloaded, `~/.cache/huggingface` absent, 0 MB | the user's explicit approval, after a host passes B1 |
| **B4** | **torch / transformers absent** | `torch`, `transformers`, `safetensors`, `huggingface_hub` are not installed anywhere on this host; `laya` 0.5.6 *is* (see §4) | install on the execution host from `services/laya/requirements.lock` (torch CPU wheel, ~200–900 MB depending on build) — deliberately **not** done here, since a package installed on a machine that cannot load the model buys nothing |
| **B5** | **only one host is visible** | this workspace can inspect the sandbox it runs in and nothing else; there is no route from here to the user's machines | run `experiments/laya/verify_host.py` on the candidate machine (§5) and hand back the profile, or the four numbers it prints |

B1 and B2 are properties of the machine, not of the project. B3 is a gate the brief put there on
purpose. B4 and B5 are logistics.

## 3. The environment verification, in full

```
$ python3 experiments/laya/verify_host.py
host        e2b.local  kernel 6.1.189+  x86_64
python      3.13.18 (/usr/local/bin/python3)
memory      1982 MB total, 1467 MB available, 0 MB swap
cgroup v2   limit 1854 MB, used 332 MB, free 1522 MB
cpu         2 cores, Intel(R) Xeon(R) Processor @ 2.60GHz, avx2=True avx512f=True
disk        20460 MB free on / · hf cache 0 MB
packages    {'numpy': '2.3.5', 'fastapi': '0.165.0', 'uvicorn': '0.54.0'}
absent      ['laya', 'vegaml', 'torch', 'transformers', 'safetensors', 'huggingface_hub',
             'cryptography']
weights     cached: none (nothing downloaded)
effective   1467 MB usable

candidate            weights   needs   available   verdict   why
  english              1700    1960       1467   NO-GO     convaiinnovations/laya/(root) @ 55cf4c4ebb4e…
      - short by 493 MB
      - no swap, so there is no cushion at all
  typed-decisions      1700    1960       1467   NO-GO     convaiinnovations/laya/typed-decisions @ 55cf4c4ebb4e…
      - short by 493 MB
      - no swap, so there is no cushion at all
  multilingual         1300    1560       1467   NO-GO     convaiinnovations/laya/multilingual @ 55cf4c4ebb4e…
      - short by 104 MB
      - no swap, so there is no cushion at all

policy      >= 4096 MB free RAM required (>= 8192 MB preferred)
            1467 MB usable of 1982 MB total: below the minimum, and its total RAM is below the
            requirement, so idling it cannot qualify

NOT READY: 0 of 3 candidate(s) fit this host — nothing was downloaded or started
```

(`verify_host.py` exits 3 in this case, so a script can gate on it.)

**Python and interpreter.** The system interpreter is 3.13.18 (the release requires ≥ 3.10; the pins
were exercised on this version). The pinned venv at `/home/user/.venv-laya` had lost its
`bin/python` symlink in the workspace snapshot — its `site-packages` survived but the environment
could not run. Phase 1.5 **repaired** it with `python3 -m venv --system-site-packages /home/user/.venv-laya`,
which recreates the interpreter links without touching `site-packages`:

```
$ /home/user/.venv-laya/bin/python -c "import sys, laya, vegaml, cryptography; print(...)"
python 3.13.18
laya 0.5.6 | vegaml 0.20.1 | cryptography 50.0.2
```

**Disk.** 20 GB free, against ~2.3 GB for all three checkpoints plus ~1.5 GB for the torch wheels —
comfortable. `/tmp` is a 992 MB tmpfs, so a download must not be staged there.

**Network.** Reaching the Hub is required exactly once, and only for the alias being evaluated.
Metadata was verified (repository metadata only — no weight bytes were fetched, and the local cache
stayed empty):

| repository @ revision | resolves | access |
|---|---|---|
| `convaiinnovations/laya` @ `55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851` | yes (sha matches) | public, **ungated** |
| `convaiinnovations/laya` @ `246177e5cb70` (head at the Phase 1.3 audit) | yes | public, ungated |
| `convaiinnovations/laya-typed-decisions` @ `1a793eb568e6718f15941d08f85432581df534e3` | yes (sha matches) | public, ungated |
| `convaiinnovations/laya-multilingual` @ `e4e9ddf21a7b1903b7acffd8814ad4307bf63a67` | yes (sha matches) | public, ungated |

**No Hugging Face token is needed**, and after acquisition `HF_HUB_OFFLINE=1` keeps the runtime off the
network entirely (`start.sh` sets it unless `LAYA_ALLOW_DOWNLOAD=1`).

**Pinned dependencies, as installed here.** `laya==0.5.6`, `vegaml==0.20.1`, `cryptography==50.0.2`
are present in the venv and import; `fastapi==0.165.0` and `uvicorn==0.54.0` are present in the system
interpreter (which the venv inherits), so the *service* could start — everything except the model.
`torch`, `transformers`, `safetensors` and `huggingface_hub` are absent and are the one install step
remaining, on the execution host (B4).

## 4. The approval package: exact sizes, revisions, memory

This is what a download decision needs. It is complete for all three candidates, which means a single
approval covers any one of them.

| candidate | download (exact bytes) | revision | resident fp32 | needs with runtime | host floor |
|---|---|---|---|---|---|
| `english` | **846 195 574 B** (846.2 MB) | `55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851` | 1 700 MB | 1 960 MB | 4 GB free |
| `typed-decisions` | **846 195 716 B** (846.2 MB) | `55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851` | 1 700 MB | 1 960 MB | 4 GB free |
| `multilingual` | **678 201 636 B** (678.2 MB) | `55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851` | 1 300 MB | 1 560 MB | 4 GB free |
| all three | **2 370 592 926 B** (2.37 GB) | — | one at a time | — | 4 GB free |

Per-file breakdown (what `laya.load` actually fetches — `rl_agent_config.json` + `model.safetensors` +
`tokenizer/*` + `encoder/*` under the subfolder), recorded in `services/laya/environment.json`:

| file | bytes |
|---|---|
| `model.safetensors` (english, repo root) | 842 609 210 |
| `typed-decisions/model.safetensors` | 842 609 220 |
| `multilingual/model.safetensors` | 643 835 514 |
| `multilingual/tokenizer/tokenizer.json` | 34 363 188 — ten times the English tokenizer |
| `tokenizer/tokenizer.json` (english / typed) | 3 583 228 each |
| `*/encoder/config.json`, `*/rl_agent_config.json` | 2–3 KB each |

Two things worth noticing in that table: the weight files are **bf16 while the CPU path loads fp32**, so
the resident figure is about twice the download and the *download size is not the memory number*; and
the pins are **one commit for all three aliases**, because `laya.serve` loads every alias from the
bundled repository (ADR-031).

The download command, **not run and not to be run until a host passes §5 and the user approves**:

```sh
HF_HUB_OFFLINE=0 ~/.venv-laya/bin/python - <<'EOF'
from huggingface_hub import snapshot_download
snapshot_download("convaiinnovations/laya",
                  revision="55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851",
                  allow_patterns=["rl_agent_config.json", "model.safetensors",
                                  "tokenizer/*", "encoder/*"])   # english only: 846 MB
EOF
sha256sum ~/.cache/huggingface/hub/models--convaiinnovations--laya/snapshots/*/model.safetensors
# then record it in services/laya/environment.json -> weight_hashes.sha256 (null today, on purpose)
```

## 5. What the user has to do, and what happens next

Only one thing is missing that I cannot do from here: **a machine to look at**. Run this on any
candidate local machine (no installation, no network, no `laya` needed — it is plain Python):

```sh
python3 experiments/laya/verify_host.py --reserve-mb 950 --json host_profile.json
```

* exit **0** = at least one candidate fits *and* the host has ≥ 4 GB free: send `host_profile.json`
  back and the next message is the execution plan with the download staged for approval;
* exit **3** = it printed the shortfall and the criterion it failed; that machine is not the host.

The pass criteria it applies, so the answer does not depend on interpretation: **≥ 4 096 MB available**
(the brief's floor; 8 192 MB preferred), the candidate's need met **with headroom** (15 % or 300 MB,
whichever is larger), AVX2 present, and ≥ 2 GB free disk. `--reserve-mb 950` accounts for GPT-2
(~750 MB) and the NOEMA backend (~200 MB), so a host that passes *with* that flag can run the
concurrent measurement, not only the single-candidate runs.

Once a host passes and the download is approved, the sequence is the one already written and rehearsed:
`docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md` §5 — install the lock, fetch one alias at the pinned commit,
record the weight hash, `services/laya/start.sh <alias>`, `healthcheck.sh` must say `ready` at
`55cf4c4e…`, `measure_service.py --start … --with-gpt2`, then development numbers on `val`, then the
single held-out read.

## 6. What is ready, so that only the host is missing

| artefact | state |
|---|---|
| adapter, audited against the pinned release's executed behaviour | done (11 wire-contract tests + 5 corrections) |
| three candidate configs + the hybrid | done, pins checked against upstream's own tables |
| harness (`--mode`, `--provider hybrid`, arm accounting, schema) | done, rehearsed end to end without weights |
| preflight (datasets, manifests, lock, schemas) | `READY: 21 checks, 0 failed, 1 warning` |
| measurement scripts (startup, memory, latency, determinism, concurrency, GPT-2) | done; `--dry-run` refuses this host with the arithmetic |
| host qualification | `experiments/laya/verify_host.py`, 15 tests, JSON profile for the approval record |
| download sizes and revisions | exact, verified from repository metadata, recorded in `environment.json` |
| weights | **none. Nothing downloaded, no cache entry, no partial file.** |

Test evidence for this phase: `tests/decision` **321 passed** (306 before this phase's host work, plus
15 for the host check); whole suite excluding `tests/real` and `tests/browser` **659 passed, 1 skipped**.

## 7. What cannot be said yet

* **No LAYA accuracy, latency or memory figure exists**, and none is implied by any number above. Every
  figure in this document is a property of a machine or of a download, not of a model.
* The 4 GB tier is a *floor that admits a run*, not a promise of comfortable latency: a 4 GB machine
  will swap-free but tight, and the honest p95 comes from `measure_service.py` on that machine, not
  from arithmetic.
* v3's frozen 0.8256 and v2's 0.7209 are untouched and remain the only measured decision numbers in
  this project.
