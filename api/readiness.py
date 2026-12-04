"""Phase 1.15 — readiness, separated from liveness.

Liveness answers "is this process alive?" and must be cheap and unconditional. Readiness
answers "can this process do useful work right now?" and must say *why not*. Conflating them is
how a container gets restarted for being unready, or stays in a load balancer after losing its
store.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Readiness:
    ready: bool
    checks: dict[str, Any] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"ready": self.ready, "checks": self.checks, "reasons": self.reasons}


def assess(*, store_ok: bool, store_detail: str, writable: bool, migration_ok: bool,
           adapter_ok: bool, attempts_in_flight: int = 0) -> Readiness:
    """Pure: everything it needs is a value, so the policy is testable without a server.

    A read-only store is **ready**: degraded mode exists precisely so that an operator can
    inspect a legacy store, and refusing traffic in that mode would defeat it. It is reported
    as a reason, not as a failure.
    """
    checks = {
        "store": {"ok": store_ok, "detail": store_detail},
        "writable": writable,
        "migration": migration_ok,
        "adapter": adapter_ok,
        "attempts_in_flight": attempts_in_flight,
    }
    reasons: list[str] = []
    if not store_ok:
        reasons.append(f"store unavailable: {store_detail}")
    if not migration_ok:
        reasons.append("migration incomplete: some conversations may be missing")
    if not adapter_ok:
        reasons.append("no model adapter: generation is impossible")
    ready = store_ok and migration_ok and adapter_ok
    if ready and not writable:
        reasons.append("read-only: generation is refused, inspection works")
    return Readiness(ready=ready, checks=checks, reasons=reasons)
