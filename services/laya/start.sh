#!/bin/sh
# Start the local LAYA decision service, loopback only.
#
# Why this script exists rather than "run laya-serve":
#
#  * **Loopback.** `laya[serve]` binds 0.0.0.0 by default. A decision service on the LAN would
#    mean user text leaving the machine, so LAYA_HOST is set here and cannot be forgotten.
#  * **One checkpoint.** The default keeps two resident; on a small machine the second one is an
#    out-of-memory kill, so LAYA_MAX_LOADED=1 and one alias is preloaded.
#  * **A memory preflight.** This machine has ~2 GB of RAM; an fp32 ModernBERT-large needs ~1.7 GB
#    before torch's own footprint. Starting anyway would produce a kernel OOM kill, and the brief
#    forbids retrying those. The preflight refuses with the arithmetic instead.
#  * **Offline after acquisition.** Once the checkpoint is in the local cache, HF_HUB_OFFLINE=1
#    keeps the runtime from reaching the Hub at all.
#
# Usage:  ./start.sh [english|multilingual|typed-decisions]
set -eu

MODEL="${1:-english}"
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PYTHON="${LAYA_PYTHON:-/home/user/.venv-laya/bin/python}"
PORT="${LAYA_PORT:-8731}"
THREADS="${LAYA_THREADS:-1}"
CHECKPOINT="${NOEMA_LAYA_CHECKPOINT:-convaiinnovations/laya}"
REVISION="${NOEMA_LAYA_REVISION:-55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851}"

# ---- preflight ------------------------------------------------------------- #
if [ ! -x "$PYTHON" ]; then
  echo "start: no interpreter at $PYTHON" >&2
  echo "       create it with: python3 -m venv --system-site-packages .venv-laya" >&2
  echo "                       .venv-laya/bin/pip install -r $HERE/requirements.lock" >&2
  exit 2
fi

if ! "$PYTHON" -c "import laya" 2>/dev/null; then
  echo "start: 'laya' is not importable from $PYTHON" >&2
  exit 2
fi

# Expected peak = base runtime + weights at the precision the CPU path actually uses (fp32).
BASE_MB=260
case "$MODEL" in
  english|typed-decisions) WEIGHTS_MB=1700 ;;
  multilingual)            WEIGHTS_MB=1300 ;;
  *) echo "start: unknown checkpoint alias '$MODEL'" >&2; exit 2 ;;
esac
NEED_MB=$((BASE_MB + WEIGHTS_MB))
HAVE_MB=$(awk '/MemAvailable/ {printf "%d", $2/1024}' /proc/meminfo)
echo "start: $MODEL needs ~${NEED_MB} MB resident; ${HAVE_MB} MB available"
if [ "$HAVE_MB" -lt "$NEED_MB" ]; then
  cat >&2 <<EOF
start: refusing to start.

  The checkpoint's weights are stored in bf16 on the Hub but LAYA loads them in fp32 on CPU
  (laya/agent.py sets dtype=torch.float32 off CUDA), so resident memory is ~$WEIGHTS_MB MB for
  $MODEL plus ~$BASE_MB MB of torch/transformers/laya — and this machine has ${HAVE_MB} MB free.

  Starting anyway would be an out-of-memory kill, which this project does not retry. Options:
    * run on a machine with >= ${NEED_MB} MB free and point NOEMA_LAYA_URL at it;
    * evaluate with a smaller reader once one fits (the brief's evaluation ceiling is 4 GB);
    * keep NOEMA_DECISION_MODE=disabled, which is the default and requires no model at all.

  Nothing is downloaded and nothing is started.
EOF
  exit 3
fi

# ---- model cache ----------------------------------------------------------- #
if [ "${LAYA_ALLOW_DOWNLOAD:-0}" != "1" ]; then
  export HF_HUB_OFFLINE=1
  export TRANSFORMERS_OFFLINE=1
fi
export LAYA_REVISION="$REVISION"

# ---- serve ----------------------------------------------------------------- #
export LAYA_HOST=127.0.0.1          # never 0.0.0.0; see the header
export LAYA_PORT="$PORT"
export LAYA_THREADS="$THREADS"      # 1 of 2 cores, so generation keeps a core of its own
export LAYA_MODELS="$MODEL"
export LAYA_MAX_LOADED=1
export LAYA_PRELOAD=1
export LAYA_DEVICE=cpu
export LAYA_LOG_LEVEL="${LAYA_LOG_LEVEL:-info}"

LOG="$HERE/laya.log"
echo "start: serving $MODEL on http://127.0.0.1:$PORT (checkpoint $CHECKPOINT @ $REVISION)"
echo "start: log -> $LOG"
exec "$PYTHON" -m laya.serve >"$LOG" 2>&1
