"""Concrete decision providers. None of them may act; they answer and are judged.

Only the deterministic provider is imported here. The HTTP adapter imports `httpx` and is
resolved lazily by `load_provider`, so a deployment that never enables a model provider never
pays for the client library — and the subsystem stays importable when LAYA's stack is absent.
"""
from __future__ import annotations

from .deterministic import DeterministicDecisionProvider
from .deterministic_v1 import DeterministicV1DecisionProvider
from .deterministic_v2 import DeterministicV2DecisionProvider

#: `DeterministicDecisionProvider` is ruleset v3 and is what "the deterministic baseline" means from
#: Phase 1.4 on. `DeterministicV1DecisionProvider` is the frozen Phase 1.3 ruleset: it is exported
#: because a comparison claim that cannot re-run the loser is not a comparison.
__all__ = ["DeterministicDecisionProvider", "DeterministicV1DecisionProvider",
           "DeterministicV2DecisionProvider"]
