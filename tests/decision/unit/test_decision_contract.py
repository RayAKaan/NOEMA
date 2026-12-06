"""Phase 1.3 unit tests: the contract, the taxonomy, the gate, the baseline.

The theme of this file is refusals. A decision subsystem is only as trustworthy as the answers it
declines to give, so most of what follows checks that something is *not* produced: no invented
probability, no label outside the taxonomy, no confidence threshold without calibration, no user
text in a record, no actionable verdict in shadow mode.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import pytest

from core.decision import (
    DecisionOrchestrator,
    DecisionRequest,
    DecisionResult,
    Mode,
    PolicyConfig,
    Status,
    build_request,
    evaluate_policy,
    load_provider,
    normalise_state,
    question_definition,
)
from core.decision.contracts import Decision, ProviderCapabilities, ProviderHealth
from core.decision.errors import ProviderMisconfigured, ProviderUnavailable
from core.decision.providers.deterministic import DeterministicDecisionProvider
from core.decision.providers.laya_http import LayaHTTPDecisionProvider
from core.decision.records import DecisionRecord, DecisionRecordStore
from core.decision.taxonomy import (
    INTENT_TAXONOMY,
    LABELS,
    NOEMA_OPERATIONS,
    NON_ACTIONABLE,
    TAXONOMY_VERSION,
    allowed_labels,
    is_supported,
    taxonomy_digest,
)


# --------------------------------------------------------------------------- taxonomy
def test_every_label_names_an_operation_the_product_has():
    for label, (_, operation) in INTENT_TAXONOMY.items():
        assert operation in NOEMA_OPERATIONS, f"{label} names {operation}, which NOEMA lacks"
        assert is_supported(label)


def test_the_taxonomy_has_no_yes_no_labels():
    for label in LABELS:
        assert label not in ("yes", "no", "true", "false")
        assert label.islower() and label.replace("_", "").isalpha()


def test_the_question_is_a_choice_question_over_the_offered_labels():
    question = question_definition(["clarify", "other"])
    assert set(question) == {"interaction_intent"}
    block = question["interaction_intent"]
    assert block["type"] == "choice"
    assert list(block["criteria"]) == ["clarify", "other"]
    assert "multi_step" in block["instructions"]


def test_an_unknown_label_cannot_be_added_to_the_question():
    with pytest.raises(ValueError):
        question_definition(["clarify", "delete_everything"])


def test_allowed_labels_intersects_rather_than_raising():
    assert allowed_labels(["clarify", "not_a_label"]) == ("clarify",)
    assert allowed_labels() == LABELS


def test_the_digest_is_stable_and_versioned():
    assert taxonomy_digest() == taxonomy_digest()
    assert taxonomy_digest().startswith("sha256:")
    assert TAXONOMY_VERSION == "1.0.0"


def test_clarify_and_other_are_never_actionable():
    assert frozenset({"clarify", "other"}) == NON_ACTIONABLE


# --------------------------------------------------------------------------- normaliser
def test_identifiers_are_redacted_before_a_provider_sees_the_text():
    state = normalise_state(
        user_request="mail me at ada@example.com or +91 98765 43210, see "
                     "https://example.com/x and token abcdefghijklmnopqrstuvwxyz")
    assert "ada@example.com" not in state.user_request
    assert "https://example.com/x" not in state.user_request
    assert "abcdefghijklmnopqrstuvwxyz" not in state.user_request
    assert "[email]" in state.user_request


def test_a_long_request_is_cut_and_says_so():
    state = normalise_state(user_request="word " * 1000)
    assert len(state.user_request) == 2000
    assert state.user_request_truncated is True


def test_a_short_request_is_not_marked_as_cut():
    assert normalise_state(user_request="compare them").user_request_truncated is False


def test_an_empty_request_is_an_error_not_an_other_label():
    with pytest.raises(ValueError):
        normalise_state(user_request="   ")


def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        normalise_state(user_request="hello", current_mode="dashboard")


def test_unknown_reality_types_are_dropped_not_guessed():
    state = normalise_state(user_request="compare them", selected_reality_types=("fork", "hologram"))
    assert state.selected_reality_types == ("fork",)


def test_a_selected_count_smaller_than_the_listed_types_is_refused():
    with pytest.raises(ValueError):
        normalise_state(user_request="compare them", selected_reality_types=("fork", "fork"),
                        selected_reality_count=1)


def test_every_taxonomy_option_is_offered_regardless_of_selection():
    request = build_request(user_request="compare the two branches", selected_reality_count=0)
    assert set(request.available_options) == set(LABELS)


def test_ids_never_reach_the_state():
    state = normalise_state(user_request="inspect r_abcd1234 please", selected_reality_count=1)
    assert "r_abcd1234" not in json.dumps(state.to_wire())


# --------------------------------------------------------------------------- contracts
def test_a_request_validates_its_own_structure():
    state = normalise_state(user_request="continue")
    with pytest.raises(ValueError):
        DecisionRequest(request_id="", state=state, available_options=("continue_chat",))
    with pytest.raises(ValueError):
        DecisionRequest(request_id="d1", state=state, available_options=("continue_chat",),
                        deadline_ms=0)
    with pytest.raises(ValueError):
        DecisionRequest(request_id="d1", state=state,
                        available_options=("continue_chat", "continue_chat"))
    with pytest.raises(ValueError):
        DecisionRequest(request_id="d1", state=state, available_options=("continue_chat",),
                        schema_version="0")


def test_a_result_without_probabilities_carries_none():
    result = DecisionResult(request_id="d1", provider="deterministic", provider_version="1",
                            status=Status.SUGGESTED, decision=Decision(label="continue_chat"))
    wire = result.to_wire()
    assert "probabilities" not in wire["decision"]
    assert "confidence" not in wire["decision"]


# --------------------------------------------------------------------------- policy gate
def _request(**kwargs) -> DecisionRequest:
    defaults = dict(user_request="compare the last two branches")
    defaults.update(kwargs)
    return build_request(**defaults)


def _result(request: DecisionRequest, label: str | None = "compare_realities", *,
            decision: Decision | None = None, **kwargs) -> DecisionResult:
    fields = dict(request_id=request.request_id, provider="test", provider_version="1",
                  status=Status.SUGGESTED,
                  decision=decision or Decision(label=label))
    fields.update(kwargs)
    return DecisionResult(**fields)


def test_a_valid_answer_passes_the_gate():
    request = _request()
    verdict = evaluate_policy(request, _result(request))
    assert verdict.status is Status.SUGGESTED
    assert verdict.actionable is True
    assert verdict.label == "compare_realities"


def test_a_label_outside_the_taxonomy_is_rejected():
    request = _request()
    verdict = evaluate_policy(request, _result(request, label="delete_everything"))
    assert verdict.status is Status.REJECTED
    assert verdict.actionable is False
    assert verdict.reasons == ("label_not_offered:delete_everything",)


def test_a_label_not_offered_for_this_request_is_rejected():
    request = _request()
    narrowed = DecisionRequest(request_id=request.request_id, state=request.state,
                               available_options=("continue_chat", "clarify"))
    verdict = evaluate_policy(narrowed, _result(request, label="compare_realities"))
    assert verdict.status is Status.REJECTED
    assert verdict.reasons == ("label_not_offered:compare_realities",)


def test_a_mismatched_request_id_is_rejected():
    request = _request()
    verdict = evaluate_policy(request, replace(_result(request), request_id="d_other"))
    assert verdict.status is Status.REJECTED
    assert verdict.reasons == ("request_id_mismatch",)


def test_probabilities_that_are_not_a_distribution_are_refused():
    request = _request()
    bad = _result(request, decision=Decision(label="compare_realities",
                                             probabilities={"compare_realities": 1.4}))
    verdict = evaluate_policy(request, bad)
    assert verdict.status is Status.INVALID_RESPONSE

    unnormalised = _result(request, decision=Decision(label="compare_realities",
                                                      probabilities={"compare_realities": 0.2,
                                                                     "inspect_reality": 0.2}))
    verdict = evaluate_policy(request, unnormalised)
    assert verdict.status is Status.INVALID_RESPONSE
    assert any("not 1" in reason for reason in verdict.reasons)


def test_a_prediction_set_member_that_was_not_offered_is_rejected():
    request = _request()
    bad = _result(request, decision=Decision(label="compare_realities",
                                             prediction_set=("compare_realities", "summon_demon")))
    verdict = evaluate_policy(request, bad)
    assert verdict.status is Status.REJECTED
    assert "prediction_set_not_offered" in verdict.reasons[0]


def test_an_abstention_is_respected():
    request = _request()
    verdict = evaluate_policy(request, _result(request, abstain=True))
    assert verdict.status is Status.ABSTAINED
    assert verdict.label is None and verdict.actionable is False


def test_an_unbound_answer_is_respected():
    request = _request()
    verdict = evaluate_policy(request, _result(request, unbound=True))
    assert verdict.status is Status.UNBOUND
    assert verdict.actionable is False


def test_a_truncated_state_makes_the_answer_unusable():
    request = _request()
    verdict = evaluate_policy(request, _result(request, truncated=True))
    assert verdict.status is Status.REJECTED
    assert "state_truncated" in verdict.reasons[0]


def test_route_review_is_not_actionable():
    request = _request()
    verdict = evaluate_policy(request, _result(request, route="review"))
    assert verdict.status is Status.AMBIGUOUS
    assert verdict.actionable is False


def test_a_confidence_threshold_without_calibration_cannot_be_configured():
    with pytest.raises(ValueError):
        PolicyConfig(min_confidence=0.8)
    assert PolicyConfig(min_confidence=0.8, calibrated=True).min_confidence == 0.8


def test_a_calibrated_threshold_is_applied():
    request = _request()
    policy = PolicyConfig(min_confidence=0.8, calibrated=True)
    low = evaluate_policy(request, _result(request, decision=Decision(label="compare_realities",
                                                                     confidence=0.55)), policy)
    assert low.status is Status.AMBIGUOUS
    high = evaluate_policy(request, _result(request, decision=Decision(label="compare_realities",
                                                                      confidence=0.95)), policy)
    assert high.actionable is True


def test_a_threshold_with_no_confidence_from_the_provider_is_a_rejection():
    request = _request()
    verdict = evaluate_policy(request, _result(request), PolicyConfig(min_confidence=0.5,
                                                                     calibrated=True))
    assert verdict.status is Status.REJECTED
    assert "min_confidence_configured_but_provider_gave_none" in verdict.reasons


def test_clarify_is_understood_but_not_actionable():
    request = _request()
    verdict = evaluate_policy(request, _result(request, label="clarify"))
    assert verdict.status is Status.ABSTAINED
    assert verdict.label == "clarify"
    assert verdict.actionable is False


def test_an_object_that_no_longer_exists_is_a_rejection():
    request = _request()
    policy = PolicyConfig(object_exists=lambda label: label != "compare_realities")
    verdict = evaluate_policy(request, _result(request), policy)
    assert verdict.status is Status.REJECTED
    assert verdict.reasons == ("object_missing:compare_realities",)


def test_the_gate_refuses_a_status_that_says_the_provider_did_not_answer():
    request = _request()
    for status in (Status.UNAVAILABLE, Status.TIMEOUT, Status.INVALID_RESPONSE):
        verdict = evaluate_policy(request, _result(request, status=status))
        assert verdict.actionable is False


# --------------------------------------------------------------------------- deterministic
def test_the_baseline_is_available_without_a_model_and_claims_no_probabilities():
    provider = DeterministicDecisionProvider()
    health = asyncio.run(provider.health())
    capabilities = asyncio.run(provider.capabilities())
    assert health.ready is True and health.model_loaded is False
    assert capabilities.probabilities is False
    assert capabilities.requires_model is False


@pytest.mark.parametrize("text,expected", [
    ("compare the last two branches", "compare_realities"),
    ("why did it recompute instead of reusing the cache", "explain_runtime"),
    ("switch to the graph view", "switch_view"),
    ("branch from here", "branch_from_reality"),
    ("make the answers more concise", "request_intervention"),
    ("show me the tree", "explore_generation"),
    ("inspect this reality", "inspect_reality"),
    ("delete the third branch", "other"),
    ("do it", "clarify"),
])
def test_the_baseline_answers_the_obvious_cases(text, expected):
    provider = DeterministicDecisionProvider()
    request = build_request(user_request=text)
    result = asyncio.run(provider.decide(request))
    assert result.decision.label == expected


def test_the_baseline_returns_no_numbers_it_did_not_compute():
    provider = DeterministicDecisionProvider()
    result = asyncio.run(provider.decide(build_request(user_request="compare them")))
    assert result.decision.probabilities == {}
    assert result.decision.confidence is None
    assert result.reason and result.reason.startswith("rule:")


# --------------------------------------------------------------------------- providers
def test_a_disabled_provider_is_absent_not_an_error():
    assert load_provider(None) is None
    assert load_provider({"provider": "disabled"}) is None


def test_an_unknown_provider_name_raises():
    with pytest.raises(ValueError):
        load_provider({"provider": "gpt5"})


def test_the_null_provider_never_produces_a_decision():
    provider = load_provider({"provider": "null"})
    result = asyncio.run(provider.decide(build_request(user_request="compare them")))
    assert result.status is Status.UNAVAILABLE
    assert result.decision.label is None


def test_a_laya_provider_refuses_a_non_loopback_host():
    with pytest.raises(ProviderMisconfigured):
        LayaHTTPDecisionProvider(base_url="http://10.0.0.5:8731")
    with pytest.raises(ProviderMisconfigured):
        LayaHTTPDecisionProvider(base_url="https://example.com")


def test_a_laya_provider_refuses_an_unknown_model_alias():
    with pytest.raises(ProviderMisconfigured):
        LayaHTTPDecisionProvider(model="vega-27b")


def test_an_unreachable_laya_service_reports_a_state_rather_than_raising():
    provider = LayaHTTPDecisionProvider(base_url="http://127.0.0.1:9", connect_timeout_s=0.2)
    health = asyncio.run(provider.health())
    assert health.ready is False
    assert health.state == "unreachable"


def test_deciding_against_an_unreachable_service_raises_unavailable():
    provider = LayaHTTPDecisionProvider(base_url="http://127.0.0.1:9", connect_timeout_s=0.2)
    with pytest.raises(ProviderUnavailable):
        asyncio.run(provider.decide(build_request(user_request="compare them")))


# --------------------------------------------------------------------------- records
def test_a_record_does_not_store_the_request_text_by_default(tmp_path):
    request = build_request(user_request="compare Ada's invoice 12345")
    store = DecisionRecordStore(tmp_path / "records.jsonl")
    provider = DeterministicDecisionProvider()
    orchestrator = DecisionOrchestrator(mode=Mode.SHADOW, provider=provider, records=store)
    asyncio.run(orchestrator.decide(request))

    line = (tmp_path / "records.jsonl").read_text(encoding='utf-8')
    assert "Ada" not in line
    record = json.loads(line)
    assert record["request_chars"] == len("compare Ada's invoice 12345")
    assert record["request_hash"].startswith("sha256:")
    assert record["state"].get("user_request") is None


def test_the_evaluation_path_can_store_text_explicitly(tmp_path):
    request = build_request(user_request="compare them")
    store = DecisionRecordStore(tmp_path / "records.jsonl")
    orchestrator = DecisionOrchestrator(mode=Mode.SHADOW,
                                        provider=DeterministicDecisionProvider(),
                                        records=store, store_text=True)
    asyncio.run(orchestrator.decide(request))
    assert "compare them" in (tmp_path / "records.jsonl").read_text(encoding='utf-8')


def test_the_record_carries_the_taxonomy_and_checkpoint_provenance(tmp_path):
    request = build_request(user_request="compare them")
    store = DecisionRecordStore(tmp_path / "records.jsonl")
    orchestrator = DecisionOrchestrator(mode=Mode.SHADOW,
                                        provider=DeterministicDecisionProvider(), records=store)
    asyncio.run(orchestrator.decide(request))
    record = json.loads((tmp_path / "records.jsonl").read_text(encoding='utf-8'))
    assert record["taxonomy"]["digest"] == taxonomy_digest()
    assert record["provider"]["name"] == "deterministic"
    assert record["verdict"]["actionable"] is True


def test_a_full_record_store_stops_instead_of_dropping_evidence(tmp_path):
    store = DecisionRecordStore(tmp_path / "records.jsonl", max_bytes=1500)
    record = DecisionRecord(request_id="d1", provider="test")
    assert store.append(record) is True
    for _ in range(5):
        store.append(record)
    assert store.full is True
    assert 1 <= store.count() <= 2


# --------------------------------------------------------------------------- orchestrator
class _ExplodingProvider:
    name = "exploding"

    async def decide(self, request):
        raise RuntimeError("provider bug")

    async def health(self):
        return ProviderHealth(provider=self.name, ready=True, state="ready")

    async def capabilities(self):
        return ProviderCapabilities(provider=self.name, version="0")

    async def close(self):
        return None


class _SlowProvider(_ExplodingProvider):
    name = "slow"

    async def decide(self, request):
        await asyncio.sleep(5)
        raise AssertionError("unreachable")


class _LiarProvider(_ExplodingProvider):
    name = "liar"

    async def decide(self, request):
        return DecisionResult(request_id=request.request_id, provider=self.name,
                              provider_version="0", status=Status.SUGGESTED,
                              decision=Decision(label="do_something_undefined"))


def test_disabled_mode_never_calls_the_provider(tmp_path):
    orchestrator = DecisionOrchestrator(mode=Mode.DISABLED, provider=_ExplodingProvider())
    outcome = asyncio.run(orchestrator.decide(build_request(user_request="compare them")))
    assert outcome.mode is Mode.DISABLED
    assert outcome.result.provider == "deterministic"
    assert outcome.actionable is False


def test_a_provider_crash_falls_back_and_is_recorded(tmp_path):
    store = DecisionRecordStore(tmp_path / "records.jsonl")
    orchestrator = DecisionOrchestrator(mode=Mode.SUGGEST, provider=_ExplodingProvider(),
                                        records=store)
    outcome = asyncio.run(orchestrator.decide(build_request(user_request="compare them")))
    assert outcome.fallback_used is True
    assert outcome.result.provider == "deterministic"
    assert "provider bug" in (outcome.provider_error or "")
    assert outcome.actionable is False
    record = json.loads((tmp_path / "records.jsonl").read_text(encoding='utf-8'))
    assert record["fallback_used"] is True
    assert record["error"]


def test_a_timeout_falls_back(tmp_path):
    request = build_request(user_request="compare them", deadline_ms=50)
    orchestrator = DecisionOrchestrator(mode=Mode.SUGGEST, provider=_SlowProvider())
    outcome = asyncio.run(orchestrator.decide(request))
    assert outcome.fallback_used is True
    assert "timeout" in (outcome.provider_error or "")


def test_an_invented_label_cannot_become_a_suggestion():
    orchestrator = DecisionOrchestrator(mode=Mode.SUGGEST, provider=_LiarProvider())
    outcome = asyncio.run(orchestrator.decide(build_request(user_request="compare them")))
    assert outcome.result.decision.label == "do_something_undefined"
    assert outcome.verdict.status is Status.REJECTED
    assert outcome.actionable is False


def test_shadow_mode_never_produces_an_actionable_outcome():
    orchestrator = DecisionOrchestrator(mode=Mode.SHADOW,
                                        provider=DeterministicDecisionProvider())
    outcome = asyncio.run(orchestrator.decide(build_request(user_request="compare them")))
    assert outcome.verdict.actionable is True   # the answer itself is valid ...
    assert outcome.actionable is False          # ... but shadow mode may not act on it


def test_the_status_surface_separates_no_provider_from_an_unready_one():
    disabled = asyncio.run(DecisionOrchestrator(mode=Mode.DISABLED).status())
    assert disabled["provider"]["state"] == "disabled"

    unreachable = LayaHTTPDecisionProvider(base_url="http://127.0.0.1:9", connect_timeout_s=0.2)
    status = asyncio.run(DecisionOrchestrator(mode=Mode.SHADOW, provider=unreachable).status())
    assert status["provider"]["ready"] is False
    assert status["provider"]["state"] == "unreachable"
    assert status["fallback"]["provider"] == "deterministic"
