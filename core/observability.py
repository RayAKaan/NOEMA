"""Phase 1.15 — structured logs and request correlation.

Source of truth: `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` Phase 1.15 (health/readiness,
structured logs, request ids) and `docs/API_AND_WEBSOCKET_SPEC.md` §9.

A product that writes free-form log lines is a product you cannot operate: you cannot answer
"what happened to request X" without grepping timestamps. So:

1. **Every record is one JSON object on one line**, with a stable key set. A log line that
   spans lines breaks the very tool that reads it.
2. **Every request carries an id**, accepted from the client when it is well-formed and
   generated otherwise — never trusted blindly, because a client-supplied id ends up in logs
   and then in someone's terminal.
3. **Nothing sensitive is logged.** The scrubbing pass drops keys that carry text, prompts or
   tokens; a log is an operational record, not a transcript.
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from typing import Any, Mapping

# 8–64 chars of [A-Za-z0-9_-]: long enough to be unique, short enough to read, and free of the
# characters that make a log line ambiguous to parse.
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

RESERVED_KEYS = frozenset({"ts", "level", "event", "request_id"})

# Values that are never written to a log, whatever they are called.
SENSITIVE_KEYS = frozenset({
    "prompt", "text", "content", "completion", "token_ids", "prompt_ids", "generated_ids",
    "authorization", "api_key", "token", "secret", "password", "cookie",
})


def new_request_id() -> str:
    return uuid.uuid4().hex


def accept_request_id(header: str | None) -> tuple[str, bool]:
    """Return `(request_id, was_accepted)`. An untrusted value is replaced, not sanitised."""
    if header and REQUEST_ID_RE.match(header):
        return header, True
    return new_request_id(), False


def scrub(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Drop sensitive keys. Recursion is deliberate: a nested prompt is still a prompt."""
    out: dict[str, Any] = {}
    for key, value in fields.items():
        if key.lower() in SENSITIVE_KEYS:
            out[key] = "[redacted]"
        elif isinstance(value, Mapping):
            out[key] = scrub(value)
        else:
            out[key] = value
    return out


def record(event: str, *, level: str = "info", request_id: str | None = None,
           clock: Any = time.time, **fields: Any) -> dict[str, Any]:
    """One log record, as a dict. The handler renders it; tests read it."""
    payload: dict[str, Any] = {
        "ts": round(clock(), 6),
        "level": level,
        "event": event,
    }
    if request_id:
        payload["request_id"] = request_id
    for key, value in scrub(fields).items():
        if key in RESERVED_KEYS:
            payload[f"ctx_{key}"] = value   # never let user fields overwrite the reserved ones
        else:
            payload[key] = value
    return payload


def render(payload: Mapping[str, Any]) -> str:
    """One line, no newlines, keys sorted so two runs diff cleanly."""
    return json.dumps(payload, separators=(",", ":"), sort_keys=True, default=str)


class JsonFormatter(logging.Formatter):
    """Attaches the record's `extra` dict to a JSON line."""

    def format(self, log_record: logging.LogRecord) -> str:  # noqa: A003 - stdlib name
        payload = record(
            getattr(log_record, "event", log_record.getMessage()),
            level=log_record.levelname.lower(),
            request_id=getattr(log_record, "request_id", None),
        )
        for key, value in vars(log_record).items():
            if key in ("args", "msg", "levelname", "levelno", "pathname", "filename",
                       "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
                       "created", "msecs", "relativeCreated", "thread", "threadName",
                       "processName", "process", "name", "taskName", "event", "request_id"):
                continue
            payload.setdefault(key, value)
        return render(payload)


def configure(level: str = "INFO") -> logging.Logger:
    """Install the JSON formatter on the `noema` logger, once."""
    logger = logging.getLogger("noema")
    logger.setLevel(level.upper())
    if not any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    return logger
