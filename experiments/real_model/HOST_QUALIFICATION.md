# Host qualification — Windows (Phase 1.7, task A4)

**What this is:** the procedure that turns "I have a GTX 1650 and 16 GB" into a measured verdict with
a timestamp. Two commands. Nothing is installed, downloaded or changed by either of them.

**What it answers:** may this machine load a model, and if not, what exactly is missing. It does
*not* answer "does the model work" — that is the execution runbook, and it starts only if this one
says `PASS` or `CONDITIONAL`.

---

## 1. Preconditions

* Windows 10 or 11, with an NVIDIA driver installed (the GTX 1650 needs one for
  `torch.cuda.is_available()`; this procedure only *reads* the driver).
* Python 3.11 or newer on `PATH` — `py -3 --version`. A **virtual environment is recommended but not
  required for qualification**: the script reports what the interpreter it runs under has.
* The NOEMA checkout.
* The machine should be **as idle as you would have it while generating**: qualification measures
  *available* RAM, and a browser with 40 tabs is a real 3–5 GB of it.

## 2. Run it

```powershell
cd <path>\to\noema
py -3 --version                                   # confirm the interpreter
py -3 experiments\real_model\verify_windows_host.py --json host_report.json
```

Optional, and worth knowing about:

| Flag | Effect |
|---|---|
| `--json host_report.json` | writes the full record — this file is the approval trail, keep it |
| `--reserve-mb 2048` | judge the host as if 2 GB must stay free for the OS and other apps |
| `--model gpt2` | change which model's cached weights are looked for (default `gpt2`) |

### What each command does, and does not do

| Command | Reads | Writes | Network | Installs |
|---|---|---|---|---|
| `py -3 --version` | interpreter version | nothing | none | nothing |
| `verify_windows_host.py` | OS/build, CPU, RAM, page file, `nvidia-smi`, interpreter, `torch`/`transformers` presence, HF cache directory listing, free disk | `host_report.json`, if `--json` is given | **none** | **nothing** |

The script never creates the Hugging Face cache, never runs `pip`, and never starts a process that
is not a query (`nvidia-smi`, `sysctl`, `vm_stat`). It is safe to run on a machine you care about.

## 3. Reading the verdict

| Verdict | Exit code | Meaning |
|---|---|---|
| `PASS` | 0 | ≥ 8 GiB available: preferred for controlled experiments |
| `CONDITIONAL` | 0 | 4–8 GiB: one model at a time, with the numbers recorded; or memory could not be measured |
| `FAIL` | 3 | < 4 GiB available: **no model is loaded on this host** |

The digest is printed as a block, and it is deliberately blunt:

```
verdict              PASS  (preferred)
available RAM        16.10 GiB
total RAM            15.92 GiB
page file / commit   20.00 GiB total, 18.00 GiB free
CPU                  8 logical · AMD64
OS                   Windows 11 Pro 23H2 (build 22631)
GPU                  NVIDIA GeForce GTX 1650 · 4096 MiB, 3900 MiB free · driver 560.94 · cc 7.5
python               3.13.4 (virtualenv)
torch                absent
transformers         absent
gpt2 weights         absent from every cache root searched
disk free            214.30 GiB at C:\...\noema
```

*(This block is illustrative of the shape only. The only numbers that count are the ones your own
run prints. Nothing on this page was measured on your machine.)*

### The arithmetic behind the verdict

GPT-2 (124M) is the model `tests/real/` and `api/app.py` default to:

| Term | Size | Source |
|---|---|---|
| resident weights, fp32 | ~500 MB | `docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md` |
| interpreter + torch + transformers | ~250 MB | measured for the LAYA work on a comparable machine |
| **before the OS, the editor and the browser** | **~0.73 GiB** | — |
| KV cache for a 32-token generation | a few MB | geometry, not a measurement |

That is why 4 GiB is the floor rather than a preference: below it there is no room for the model and
the OS, and the kernel's only remaining option is the OOM killer.

## 4. When it says FAIL

Do not start the model. Nothing in this repository will try: `tests/real` skips, and the API defaults
to the fake adapter. Record the report and the numbers.

Failures are read as *arithmetic*, not as judgement:

1. Re-run **once** with the machine genuinely idle (close the browser, the IDE, Docker Desktop) and
   `--reserve-mb 0`. One re-measurement is a measurement; retrying until the number looks better is
   not.
2. If it still fails, that is the finding. Write it into `HOST_QUALIFICATION.md`'s results section
   with the number and the shortfall.

**Not allowed to fix a FAIL:** changing the page file, installing a driver, overclocking, disabling
Windows services, or "just trying it anyway to see". The first of those is an approval gate (G-3);
the last is how a phase produces a number it cannot defend.

## 5. What the report carries

`host_report.json` contains every measured value, the verdict, the reasons, and — importantly — the
`approvals_required` list: which of the phase's gates (weights, dependencies) are still open on this
machine. That list is what the next step consumes.

## 6. Then

* verdict `PASS` or `CONDITIONAL` → `EXECUTION_RUNBOOK.md`, which starts by asking the download
  question and stops until it is answered.
* verdict `FAIL` → stop. The phase's deliverable becomes this report and the shortfall.

## 7. Results section (filled in after your run — not yet)

| Field | Value |
|---|---|
| Measured at | *(fill from `host_report.json` → `generated_at`)* |
| Verdict / band | *(fill)* |
| Available RAM (GiB) | *(fill)* |
| Total RAM (GiB) | *(fill)* |
| Page file / commit (GiB) | *(fill)* |
| CPU / logical processors | *(fill)* |
| OS | *(fill)* |
| GPU / VRAM free / driver / compute capability | *(fill)* |
| Python / virtualenv | *(fill)* |
| torch / CUDA available | *(fill)* |
| transformers | *(fill)* |
| `gpt2` weights present | *(fill)* |
| Disk free | *(fill)* |
| Approvals required | *(fill)* |

Leaving this table blank is correct until the run happens. A pre-filled table is a fabricated
measurement.
