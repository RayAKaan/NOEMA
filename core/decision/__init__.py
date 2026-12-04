"""Decision subsystem: an optional, replaceable source of *recommendations*.

Nothing in here may create a Reality, mutate a token history, plan a cache reuse or touch a
checkpoint. The ownership split is enforced by what this package is allowed to import: it
speaks in `DecisionRequest`/`DecisionResult` and knows nothing about the engine.

The one rule the whole package exists to keep:

    A provider may recommend. NOEMA validates. The user decides.
"""
from __future__ import annotations

from .contracts import (
    DecisionRequest,
    DecisionResult,
    DecisionState,
    ProviderCapabilities,
    ProviderHealth,
    Status,
)
from .errors import (
    DecisionError,
    InvalidDecisionResponse,
    ProviderTimeout,
    ProviderUnavailable,
)
from .normalizer import build_request, normalise_state
from .orchestrator import DecisionOrchestrator, Mode, Outcome
from .policy import PolicyConfig, PolicyVerdict
from .policy import evaluate as evaluate_policy
from .provider import DecisionProvider, load_provider
from .taxonomy import INTENT_TAXONOMY, TAXONOMY_VERSION, allowed_labels, question_definition

__all__ = [
    "INTENT_TAXONOMY",
    "TAXONOMY_VERSION",
    "DecisionError",
    "DecisionOrchestrator",
    "DecisionProvider",
    "DecisionRequest",
    "DecisionResult",
    "DecisionState",
    "InvalidDecisionResponse",
    "Mode",
    "Outcome",
    "PolicyConfig",
    "PolicyVerdict",
    "ProviderCapabilities",
    "ProviderHealth",
    "ProviderTimeout",
    "ProviderUnavailable",
    "Status",
    "allowed_labels",
    "build_request",
    "evaluate_policy",
    "load_provider",
    "normalise_state",
    "question_definition",
]
