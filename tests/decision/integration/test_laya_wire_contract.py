"""The adapter against the pinned release's *own* server code, not against my reading of it.

Phase 1.3 audited `core/decision/providers/laya_http.py` by reading `laya/serve.py` of 0.5.6, and
the stub tests in `test_laya_adapter.py` re-state that reading. A re-statement cannot disagree
with the reading it was written from: if the adapter and the stub share a wrong assumption, both
stay green.

This file closes that gap without weights. `laya.serve.create_app(router=...)` accepts an injected
router, so the real FastAPI app — real routes, request limits, auth check, JEV projection,
`Server-Timing` header and admission gate — is served on a loopback socket by
`experiments/laya/stub_service.py`, and the real adapter is pointed at it. Everything asserted
below is therefore a fact about the pinned release rather than a description of one.

Skipped when `laya` is not importable: NOEMA never depends on it, and a machine without the
pinned service installed must still run the suite.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx
import pytest

pytest.importorskip("laya.serve", reason="the pinned LAYA release is not installed here")
pytest.importorskip("fastapi", reason="laya[serve] extras are not installed here")
pytest.importorskip("uvicorn", reason="laya[serve] extras are not installed here")

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "experiments" / "laya") not in sys.path:
    sys.path.insert(0, str(ROOT / "experiments" / "laya"))

import stub_service  # noqa: E402

from core.decision import build_request  # noqa: E402
from core.decision.errors import ProviderUnavailable  # noqa: E402
from core.decision.providers.laya_http import (  # noqa: E402
    LAYA_RELEASE,
    LayaHTTPDecisionProvider,
)

REVISION = "55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851"


def scenario(main):
    """Run one test's async body on one loop.

    A provider's `httpx.AsyncClient` belongs to the loop that created it, so a test that calls
    `asyncio.run` twice would drive a closed loop; each test below therefore opens the provider,
    acts and closes inside a single coroutine.
    """
    return asyncio.run(main())


def request(text: str = "draw me a red cube"):
    return build_request(user_request=text, current_mode="chat",
                         selected_reality_count=0, execution_mode="suggest")


def provider(url: str, **kwargs) -> LayaHTTPDecisionProvider:
    return LayaHTTPDecisionProvider(base_url=url, model="english", **kwargs)


# --------------------------------------------------------------------------- the wire
def test_the_real_health_payload_is_the_shape_the_adapter_reads():
    """`loaded`/`revisions`/`device`, with `revisions` keyed by alias — see `_revision_for`."""
    app = stub_service.build_app(alias="english", revision=REVISION)
    with stub_service.running_service(app) as url:
        payload = httpx.get(url + "/health", timeout=10).json()
        assert payload["loaded"] == ["english"]
        assert payload["revisions"] == {"english": REVISION}
        assert payload["device"] == "cpu"

        instance = provider(url, expected_revision=REVISION)

        async def main():
            health = await instance.health()
            await instance.close()
            return health

        health = scenario(main)
    assert health.ready is True
    assert health.checkpoint_revision == REVISION


def test_a_real_decision_round_trips_through_the_pinned_route():
    app = stub_service.build_app(alias="english", revision=REVISION)
    with stub_service.running_service(app) as url:
        instance = provider(url, expected_revision=REVISION)

        async def main():
            result = await instance.decide(request())
            await instance.close()
            return result

        result = scenario(main)

    assert result.decision.label == "continue_chat"
    assert result.decision.probabilities, "the pinned release returns a full distribution"
    assert abs(sum(result.decision.probabilities.values()) - 1.0) < 0.02
    assert result.decision.confidence is not None, (
        "0.5.6 puts `confidence` on the choice answer (laya/agent.py); the adapter reads it")
    assert result.latency_ms is not None and result.latency_ms > 0


def test_the_wire_carries_no_version_so_the_adapter_records_the_pinned_release():
    """`{model, answers, usage, routing}` has no `version` field in 0.5.6.

    Before Phase 1.5 the adapter recorded `""` here — a stored result naming nothing.
    """
    app = stub_service.build_app(alias="english", revision=REVISION)
    with stub_service.running_service(app) as url:
        payload = httpx.post(url + "/v1/systemone", timeout=10, json={
            "state": {"user_request": "x"}, "model": "english",
            "questions": {"interaction_intent": {
                "type": "choice", "instructions": "i",
                "criteria": {"continue_chat": "a", "clarify": "b"}}},
        }).json()
        instance = provider(url)

        async def main():
            result = await instance.decide(request())
            await instance.close()
            return result

        result = scenario(main)
    assert "version" not in payload
    assert set(payload) >= {"model", "answers"}
    assert result.provider_version == LAYA_RELEASE == "0.5.6"


def test_a_key_locked_service_withholds_detail_and_is_not_read_as_ready():
    """An unauthorised `/health` on 0.5.6 is `200 {"status": "ok"}` and nothing else (#812).

    That body has no `loaded` field at all. Reading the absence as readiness — which the adapter
    did before Phase 1.5 — reports the service as `ready` while it has said nothing about which
    checkpoint is resident, and then lets a decision be made against a checkpoint nobody checked.
    """
    app = stub_service.build_app(alias="english", revision=REVISION, api_key="correct-horse")
    with stub_service.running_service(app) as url:
        response = httpx.get(url + "/health", timeout=10)
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

        async def main():
            anonymous = provider(url)
            without = await anonymous.health()
            await anonymous.close()
            wrong = provider(url, api_key="wrong")
            rejected = await wrong.health()
            await wrong.close()
            return without, rejected

        health, rejected = scenario(main)
        assert health.ready is False
        assert health.state == "unauthorized"
        assert "NOEMA sent no token" in health.detail
        assert rejected.ready is False
        assert rejected.state == "unauthorized"
        assert "rejected" in rejected.detail


def test_the_same_key_locked_service_is_ready_once_the_token_is_right():
    app = stub_service.build_app(alias="english", revision=REVISION, api_key="correct-horse")
    with stub_service.running_service(app) as url:
        instance = provider(url, api_key="correct-horse", expected_revision=REVISION)

        async def main():
            health = await instance.health()
            result = await instance.decide(request())
            await instance.close()
            return health, result

        health, result = scenario(main)
    assert health.ready is True
    assert health.checkpoint_revision == REVISION
    assert result.decision.label == "continue_chat"


def test_an_empty_service_is_model_not_loaded_and_refuses_to_decide():
    app = stub_service.build_app(alias="english", mode="empty")
    with stub_service.running_service(app) as url:
        instance = provider(url)

        async def main():
            health = await instance.health()
            with pytest.raises(ProviderUnavailable):
                await instance.decide(request())
            await instance.close()
            return health

        health = scenario(main)
    assert health.ready is False
    assert health.state == "model_not_loaded"


def test_a_real_truncation_report_reaches_the_adapter():
    """`usage.truncated` / `state_tokens_dropped` are upstream's keys, spelled upstream's way."""
    app = stub_service.build_app(alias="english", revision=REVISION, mode="truncate")
    with stub_service.running_service(app) as url:
        instance = provider(url)

        async def main():
            result = await instance.decide(request())
            await instance.close()
            return result

        result = scenario(main)
    assert result.truncated is True
    assert "state_truncated_by_provider" in result.warnings


def test_the_decision_route_is_authenticated_even_though_health_is_not():
    """`/health` degrades to liveness for an unknown caller; `/v1/systemone` raises 401."""
    app = stub_service.build_app(alias="english", revision=REVISION, api_key="correct-horse")
    with stub_service.running_service(app) as url:
        response = httpx.post(url + "/v1/systemone", timeout=10, json={"questions": {}})
    assert response.status_code == 401


def test_the_adapter_closes_cleanly_when_it_owns_its_client():
    """`close()` is called through the orchestrator; a real client must not leak a connection."""
    app = stub_service.build_app(alias="english", revision=REVISION)
    with stub_service.running_service(app) as url:
        instance = provider(url)

        async def main():
            await instance.health()
            await instance.close()

        scenario(main)
    assert instance._client.is_closed is True


def test_the_real_answer_carries_both_confidences_and_the_calibrated_one_is_used():
    """0.5.6 returns `confidence` (entropy) *and* `answer_confidence` (`max(p)`), and says of the
    first that it is "not what temperature scaling fits and not what the reported ECE measures"
    (`laya/common.py::confidence_from_probs`). A provider asked for a confidence must give the one a
    threshold is defined against.
    """
    app = stub_service.build_app(alias="english", revision=REVISION)
    with stub_service.running_service(app) as url:
        payload = httpx.post(url + "/v1/systemone", timeout=10, json={
            "state": {"user_request": "x"}, "model": "english",
            "questions": {"interaction_intent": {
                "type": "choice", "instructions": "i",
                "criteria": {"continue_chat": "a", "clarify": "b"}}},
        }).json()
        instance = provider(url)

        async def main():
            result = await instance.decide(request())
            await instance.close()
            return result

        result = scenario(main)

    answer = payload["answers"]["interaction_intent"]
    assert "confidence" in answer and "answer_confidence" in answer
    assert answer["answer_confidence"] == max(answer["probabilities"].values())
    assert result.decision.confidence == answer["answer_confidence"]
    assert "confidence_is_entropy_confidence_not_max_probability" not in result.warnings



def test_the_entropy_only_fallback_is_named_in_the_warnings():
    from core.decision.providers.laya_http import LayaHTTPDecisionProvider

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "loaded": ["english"],
                                             "revisions": {"english": REVISION}, "device": "cpu"})
        return httpx.Response(200, json={
            "model": "english",
            "answers": {"interaction_intent": {"type": "choice", "choice": "clarify",
                                               "confidence": 0.4,
                                               "probabilities": {"clarify": 0.7,
                                                                 "continue_chat": 0.3}}},
            "usage": {"truncated": False},
        })

    instance = LayaHTTPDecisionProvider(
        base_url="http://127.0.0.1:8731", model="english",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler),
                                 base_url="http://127.0.0.1:8731"))

    async def main():
        result = await instance.decide(request())
        await instance.close()
        return result

    result = scenario(main)
    assert result.decision.confidence == 0.4
    assert "confidence_is_entropy_confidence_not_max_probability" in result.warnings
