#!/usr/bin/env bash
# Run every Phase 1.6.2 gate, locally, in the same order and with the same commands as
# .github/workflows/ci.yml. This is the "one command" the roadmap asked for: if it is green here,
# the eight CI jobs have nothing to find.
#
#   tools/ci_local.sh              # all eight gates
#   tools/ci_local.sh A F G        # only the named gates
#
# Differences from CI, stated so they are not mistaken for parity:
#   * `npm ci` is skipped when `web/node_modules` already exists (the lockfile is still what CI
#     installs; locally we reuse what is there);
#   * `playwright install` is skipped when a Chromium build is already present;
#   * no caches are uploaded and no artifacts are published — the gates themselves are identical.
#
# Exit status is non-zero if any gate failed. Every gate runs even when an earlier one fails, so a
# single pass reports the whole picture.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

# Find the interpreter that has the pinned dependencies. This sandbox keeps the venv outside the
# checkout (`../.venv-laya`), so the search is explicit rather than assumed: a gate that silently
# runs on a different interpreter than CI would report a different suite.
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for candidate in .venv-laya/bin/python ../.venv-laya/bin/python "$HOME/.venv-laya/bin/python" \
                   .venv/bin/python python3; do
    if [ -x "$candidate" ]; then PY="$candidate"; break; fi
  done
fi
echo "interpreter: $PY ($("$PY" -V 2>&1))"

# Prefer the lint/type versions installed next to the interpreter — that is what
# requirements-ci.txt pins — and fall back to PATH only when the interpreter has no copy, so a
# local run cannot quietly use a different ruff or mypy than CI installs.
tool() { # tool <module> -> prints the command that runs it
  if "$PY" -c "import $1" >/dev/null 2>&1; then echo "$PY -m $1"; else echo "$1"; fi
}
RUFF="$(tool ruff)"
MYPY="$(tool mypy)"
echo "ruff: $($RUFF --version) | mypy: $($MYPY --version | cut -d' ' -f2-)"

WANTED=("$@")
RESULTS=()
FAILED=0

want() { # want <letter>  -> true if this gate was requested
  [ ${#WANTED[@]} -eq 0 ] && return 0
  for w in "${WANTED[@]}"; do [ "$w" = "$1" ] && return 0; done
  return 1
}

record() { # record <letter> <name> <exit-code>
  if [ "$3" -eq 0 ]; then RESULTS+=("PASS  $1  $2"); else RESULTS+=("FAIL  $1  $2"); FAILED=1; fi
}

mkdir -p reports

if want A; then
  echo "=== A · pytest (CPU, real-model and browser suites excluded)"
  "$PY" -m pytest tests --ignore=tests/real --ignore=tests/browser \
    -o addopts="" -p no:cacheprovider -q -rfEs --junitxml=reports/pytest-cpu.xml
  rc=$?
  if [ $rc -eq 0 ] && "$PY" tools/report_skips.py reports/pytest-cpu.xml; then rc=0; else rc=1; fi
  record A "pytest (CPU)" $rc
fi

if want B; then
  echo "=== B · pytest (browser, Chromium)"
  "$PY" -m pytest tests/browser -o addopts="" -p no:cacheprovider -q -rfEs \
    --junitxml=reports/pytest-browser.xml
  rc=$?
  if [ $rc -eq 0 ] && "$PY" tools/report_skips.py reports/pytest-browser.xml; then rc=0; else rc=1; fi
  record B "pytest (browser)" $rc
fi

if want C; then
  echo "=== C · tsc --noEmit"
  ( cd web && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npx tsc --noEmit -p . )
  record C "tsc --noEmit" $?
fi

if want D; then
  echo "=== D · build:single"
  ( cd web && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run build:single \
      && test -s dist/noema.js && test -s dist/noema.css && ls -l dist/ )
  record D "build:single" $?
fi

if want E; then
  echo "=== E · verify_implementation.py"
  "$PY" verify_implementation.py
  record E "verify_implementation.py" $?
fi

if want F; then
  echo "=== F · ruff"
  $RUFF check core api adapters store services web tests verify_implementation.py \
    --output-format concise
  rc=$?
  if [ $rc -eq 0 ] && "$PY" tools/quality_baseline.py check ruff; then rc=0; else rc=1; fi
  record F "ruff" $rc
fi

if want G; then
  echo "=== G · mypy"
  $MYPY --no-error-summary > reports/mypy-report.txt 2>&1
  echo "  $(grep -c 'error:' reports/mypy-report.txt || true) pinned type errors (reported above, not suppressed)"
  "$PY" tools/quality_baseline.py check mypy
  record G "mypy" $?
fi

if want H; then
  echo "=== H · coverage floor"
  "$PY" -m pytest tests --ignore=tests/real --ignore=tests/browser \
    -o addopts="" -p no:cacheprovider -q \
    --cov=core --cov=api --cov=store --cov=adapters \
    --cov-report=json:coverage.json --cov-report=term
  rc=$?
  if [ $rc -eq 0 ] && "$PY" tools/coverage_floor.py coverage.json; then rc=0; else rc=1; fi
  record H "coverage floor" $rc
fi

echo
echo "================ Phase 1.6.2 gates ================"
printf '%s\n' "${RESULTS[@]}"
echo "==================================================="
[ $FAILED -eq 0 ] || { echo "one or more gates FAILED"; exit 1; }
echo "all selected gates passed"
