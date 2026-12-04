#!/bin/sh
# Report the decision service's health the way NOEMA sees it, not the way it sees itself.
#
# Uses the same endpoint the adapter polls (`GET /health`) and prints the two facts that decide
# whether a decision may be made: is a checkpoint resident, and which revision is it.
#
# Three answers get three different diagnoses, because they mean three different things:
#
#   ready              a checkpoint is resident; loaded/revisions/device are printed
#   model_not_loaded   the service says `loaded: []` -- up, nothing resident
#   detail_withheld    200 with no `loaded` field at all. The pinned release answers a caller it
#                      does not authorise with `{"status": "ok"}` and nothing else
#                      (`laya/serve.py::LIVENESS_ONLY`, upstream #812), so an unauthenticated
#                      probe cannot tell "nothing resident" from "not allowed to ask". Reporting
#                      that as `model_not_loaded` would send an operator to look at the wrong
#                      thing. Set LAYA_API_KEY to authenticate the probe.
#
# Exit status is 0 only for `ready`.
set -eu
HOST="${LAYA_HOST:-127.0.0.1}"
PORT="${LAYA_PORT:-8731}"
URL="http://$HOST:$PORT/health"
PYTHON="${LAYA_PYTHON:-python3}"

exec "$PYTHON" - "$URL" "${LAYA_API_KEY:-}" <<'PY'
import json, sys, urllib.error, urllib.request

url, api_key = sys.argv[1], sys.argv[2]
request = urllib.request.Request(url)
if api_key:
    request.add_header("Authorization", f"Bearer {api_key}")
try:
    with urllib.request.urlopen(request, timeout=3) as response:
        payload = json.load(response)
except urllib.error.HTTPError as exc:
    print(f"unauthorized  {url}: HTTP {exc.code} (the service rejected the bearer token)")
    raise SystemExit(1)
except urllib.error.URLError as exc:
    print(f"unreachable   {url}: {exc.reason}")
    raise SystemExit(1)

if not isinstance(payload, dict):
    print(f"unrecognised  {url}: the body is not a JSON object")
    raise SystemExit(1)

loaded = payload.get("loaded")
revisions = payload.get("revisions") or {}
if "loaded" not in payload:
    if payload.get("status") == "ok":
        print(f"detail_withheld  service answers liveness only ({sorted(payload)}); "
              f"set LAYA_API_KEY if the service is key-locked")
    else:
        print(f"unrecognised  service answered with no 'loaded' field (keys {sorted(payload)})")
    raise SystemExit(1)

if not loaded:
    print(f"model_not_loaded  service answers, no checkpoint resident ({url})")
    raise SystemExit(1)

revision_note = "" if revisions else "  (revision not reported: NOEMA cannot pin what it loaded)"
print(f"ready         loaded={loaded} revisions={revisions} "
      f"device={payload.get('device')}{revision_note}")
PY
