#!/bin/sh
# Stop the local LAYA service started by start.sh. Only ever kills the pid file's process.
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PIDFILE="$HERE/laya.pid"

if [ ! -f "$PIDFILE" ]; then
  echo "stop: no pid file; is the service running? (it records $PIDFILE)" >&2
  exit 2
fi
PID=$(cat "$PIDFILE")
if ! kill -0 "$PID" 2>/dev/null; then
  echo "stop: process $PID is already gone; removing a stale pid file"
  rm -f "$PIDFILE"
  exit 0
fi
kill "$PID"
i=0
while kill -0 "$PID" 2>/dev/null; do
  i=$((i + 1))
  if [ "$i" -gt 20 ]; then
    echo "stop: process $PID did not exit after 10 s; sending SIGKILL" >&2
    kill -9 "$PID" 2>/dev/null || true
    break
  fi
  sleep 0.5
done
rm -f "$PIDFILE"
echo "stop: stopped $PID"
