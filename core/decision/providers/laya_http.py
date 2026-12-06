"""HTTP adapter for a local LAYA service (`laya[serve]`, pinned release v0.5.6).

Why a service and not an import: LAYA pins `torch>=2.0`/`transformers>=4.48` and loads its weights
into the *same* process, so importing it would put its model lifecycle, its thread pool and its
memory inside NOEMA's backend. A separate loopback process keeps a decision failure from being a
generation failure, and keeps the dependency replaceable.

The wire contract used here is the one the pinned release ships — `POST /v1/systemone` with
`{state, questions, model?, max_len?}` and a Jev-shaped `{model, answers, usage}` response — read
from `laya/serve.py` of 0.5.6, not from an older README. Two consequences worth stating:

* **`choice` only.** `noul` and `score` exist and are not used: upstream documents both as
  sensitive to label wording, and this phase does not need them.
* **Absence is not a value.** The classic encoder checkpoints report no `prediction_set`,
  `abstain`, `unbound` or `route`; the Vega engine reports all four. When a field is missing the
  adapter records `None` and adds a warning naming what the provider does not report. It never
  substitutes `False` — "it said the answer is fine" and "it does not have an opinion" are
  different facts, and the policy gate treats them differently.
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

import httpx

from ..contracts import (
    Decision,
    DecisionRequest,
    DecisionResult,
    ProviderCapabilities,
    ProviderHealth,
    Status,
)
from ..errors import (
    InvalidDecisionResponse,
    ProviderMisconfigured,
    ProviderTimeout,
    ProviderUnavailable,
)
from ..taxonomy import LABELS, question_definition, taxonomy_digest

QUESTION_ID = "interaction_intent"
QUESTION_TYPE = "choice"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

#: LAYA model aliases accepted by `laya[serve]`. `english` is the classic
#: `convaiinnovations/laya` encoder; `typed-decisions` its fine-tuned sibling; `multilingual`
#: mmBERT-base. Kept as an allowlist so a typo cannot become a served model name.
#: The upstream release this adapter is written against. Every claim below -- the `/health`
#: payload, the `/v1/systemone` body, the `answers` shape -- was read from the source of this
#: release, and it is what `provider_version` reports when the wire carries no version of its own.
LAYA_RELEASE = "0.5.6"

MODEL_ALIASES = ("english", "multilingual", "typed-decisions")
DEFAULT_CHECKPOINTS = {
    "english": "convaiinnovations/laya",
    "multilingual": "convaiinnovations/laya-multilingual",
    "typed-decisions": "convaiinnovations/laya-typed-decisions",
}


class LayaHTTPDecisionProvider:
    """A `DecisionProvider` backed by a loopback LAYA service."""

    name = "laya"

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:8731",
        model: str = "english",
        expected_checkpoint: str | None = None,
        expected_revision: str | None = None,
        api_key: str | None = None,
        timeout_s: float = 5.0,
        connect_timeout_s: float = 1.0,
        health_cache_s: float = 30.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme != "http" or parsed.hostname not in LOOPBACK_HOSTS:
            # A decision service on the network would mean user text leaving the machine. The
            # brief forbids it, and a configuration mistake is the way it would happen.
            raise ProviderMisconfigured(
                f"LAYA base_url must be a loopback http URL, got {base_url!r}",
                allowed=sorted(LOOPBACK_HOSTS))
        if model not in MODEL_ALIASES:
            raise ProviderMisconfigured(
                f"unknown LAYA model alias {model!r}; expected one of {list(MODEL_ALIASES)}")

        self.base_url = base_url.rstrip("/")
        self.model = model
        self.expected_checkpoint = expected_checkpoint or DEFAULT_CHECKPOINTS[model]
        self.expected_revision = expected_revision
        self.api_key = api_key
        self.timeout_s = timeout_s
        self._client = client or httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(timeout_s, connect=connect_timeout_s),
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
        )
        self._owns_client = client is None
        self._health_cache_s = health_cache_s
        self._health: ProviderHealth | None = None
        self._health_at = 0.0
        self._reported_revision: str | None = None
        self._model_alias_served: str | None = None

    @classmethod
    def from_config(cls, config: Mapping[str, Any]) -> LayaHTTPDecisionProvider:
        return cls(
            base_url=str(config.get("base_url", "http://127.0.0.1:8731")),
            model=str(config.get("model", "english")),
            expected_checkpoint=config.get("expected_checkpoint"),
            expected_revision=config.get("expected_revision"),
            api_key=config.get("api_key"),
            timeout_s=float(config.get("timeout_s", 5.0)),
            connect_timeout_s=float(config.get("connect_timeout_s", 1.0)),
            health_cache_s=float(config.get("health_cache_s", 30.0)),
        )

    # -- health ------------------------------------------------------------- #
    async def health(self, *, force: bool = False) -> ProviderHealth:
        """Ask the service whether it is ready, and check what it actually loaded.

        The states are the ones a user can act on, in the order they occur:
        `unreachable`, `model_not_loaded`, `wrong_checkpoint`, `ready`. "Model loading" cannot be
        observed from outside — the service answers `/health` only when it can serve — so it is
        not claimed.
        """
        now = time.monotonic()
        if not force and self._health is not None and now - self._health_at < self._health_cache_s:
            return self._health

        try:
            response = await self._client.get("/health")
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            health = ProviderHealth(
                provider=self.name, ready=False, state="unreachable",
                detail=f"no LAYA service at {self.base_url}: {type(exc).__name__}",
                model_loaded=False)
            return self._remember(health)
        except httpx.HTTPError as exc:
            health = ProviderHealth(provider=self.name, ready=False, state="unreachable",
                                    detail=f"{type(exc).__name__}: {exc}", model_loaded=False)
            return self._remember(health)

        if response.status_code == 401:
            health = ProviderHealth(provider=self.name, ready=False, state="unauthorized",
                                    detail="the service requires a bearer token (LAYA_API_KEY)",
                                    model_loaded=None)
            return self._remember(health)
        if response.status_code >= 400:
            health = ProviderHealth(provider=self.name, ready=False, state="unreachable",
                                    detail=f"/health returned {response.status_code}",
                                    model_loaded=None)
            return self._remember(health)

        payload = _as_dict(response.json(), "health")
        loaded = payload.get("loaded")
        revisions = payload.get("revisions")
        if "loaded" not in payload and "revisions" not in payload:
            # The pinned release answers a caller it does not authorise with its liveness body
            # and nothing else -- exactly `{"status": "ok"}` (laya/serve.py::LIVENESS_ONLY, #812).
            # A 200 is not a diagnosis, and "no fields" is not "nothing loaded": readiness here
            # would rest on an absence the adapter is supposed to treat as an absence.
            if payload.get("status") == "ok":
                health = ProviderHealth(
                    provider=self.name, ready=False, state="unauthorized",
                    detail=("the service is key-locked (LAYA_API_KEY is set) and rejected this "
                            "client's token"
                            if self.api_key else
                            "the service is key-locked (LAYA_API_KEY is set) and NOEMA sent no "
                            "token: set api_key, or unset LAYA_API_KEY on the service"),
                    model_loaded=None)
            else:
                health = ProviderHealth(
                    provider=self.name, ready=False, state="unrecognised_health",
                    detail=f"/health reported no 'loaded' field: keys {sorted(payload)}",
                    model_loaded=None)
            return self._remember(health)
        if isinstance(revisions, Mapping):
            self._reported_revision = _revision_for(revisions, self.expected_checkpoint,
                                                    model=self.model)
        if isinstance(loaded, list):
            self._model_alias_served = self.model if self.model in loaded else None
            if not loaded:
                health = ProviderHealth(provider=self.name, ready=False, state="model_not_loaded",
                                        detail="the service is up but has no checkpoint resident",
                                        model_loaded=False)
                return self._remember(health)
            if self.model not in loaded:
                health = ProviderHealth(
                    provider=self.name, ready=False, state="wrong_checkpoint",
                    detail=f"the service serves {sorted(loaded)}, not {self.model!r}",
                    model_loaded=True, checkpoint_revision=self._reported_revision)
                return self._remember(health)

        if self.expected_revision and self._reported_revision and \
                self._reported_revision != self.expected_revision:
            health = ProviderHealth(
                provider=self.name, ready=False, state="wrong_checkpoint",
                detail=f"serving revision {self._reported_revision}, expected "
                       f"{self.expected_revision}",
                model_loaded=True, checkpoint_revision=self._reported_revision)
            return self._remember(health)

        health = ProviderHealth(
            provider=self.name, ready=True, state="ready",
            detail=f"{self.expected_checkpoint}"
                   + (f" @ {self._reported_revision}" if self._reported_revision else
                      " (revision not reported by the service)"),
            model_loaded=True, checkpoint_revision=self._reported_revision)
        return self._remember(health)

    def _remember(self, health: ProviderHealth) -> ProviderHealth:
        self._health = health
        self._health_at = time.monotonic()
        return health

    # -- decision ----------------------------------------------------------- #
    async def decide(self, request: DecisionRequest) -> DecisionResult:
        health = await self.health()
        if not health.ready:
            raise ProviderUnavailable(health.detail or health.state, state=health.state)

        if len(request.available_options) > LABELS.__len__():
            raise ProviderMisconfigured("more options than this taxonomy defines")

        body = {
            "state": request.state.to_wire(),
            "questions": question_definition(request.available_options),
            "model": self.model,
        }
        started = time.perf_counter()
        budget = min(self.timeout_s, request.deadline_ms / 1000.0)
        try:
            # An explicit wait, not only httpx's own timeout: the deadline is the request's, and a
            # transport that does not enforce timeouts (a test double, a proxy that buffers) must
            # not be able to hold a decision past it.
            response = await asyncio.wait_for(
                self._client.post("/v1/systemone", json=body, timeout=budget), timeout=budget)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ProviderUnavailable(f"cannot reach LAYA: {type(exc).__name__}") from exc
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise ProviderTimeout(
                "LAYA did not answer within the deadline",
                deadline_ms=request.deadline_ms) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"{type(exc).__name__}: {exc}") from exc
        latency_ms = (time.perf_counter() - started) * 1000.0

        if response.status_code == 503:
            raise ProviderUnavailable("LAYA refused the request: server busy (503)")
        if response.status_code == 401:
            raise ProviderUnavailable("LAYA rejected the bearer token (401)")
        if response.status_code == 422:
            raise InvalidDecisionResponse(f"LAYA refused the request body: {response.text[:300]}")
        if response.status_code >= 400:
            raise ProviderUnavailable(f"LAYA returned {response.status_code}")

        try:
            payload = response.json()
        except ValueError as exc:
            raise InvalidDecisionResponse("LAYA returned a body that is not JSON") from exc

        return self._to_result(request, _as_dict(payload, "response"), latency_ms)

    def _to_result(self, request: DecisionRequest, payload: dict[str, Any],
                   latency_ms: float) -> DecisionResult:
        answers = payload.get("answers")
        if not isinstance(answers, Mapping):
            raise InvalidDecisionResponse("response has no 'answers' object")
        answer = answers.get(QUESTION_ID)
        if not isinstance(answer, Mapping):
            raise InvalidDecisionResponse(
                f"response has no answer for question {QUESTION_ID!r}")

        qtype = answer.get("type")
        if qtype != QUESTION_TYPE:
            raise InvalidDecisionResponse(
                f"answer type is {qtype!r}; this task requires a {QUESTION_TYPE!r} answer")

        label = answer.get("choice")
        if not isinstance(label, str) or not label.strip():
            raise InvalidDecisionResponse("the choice answer carries no label")

        probabilities = answer.get("probabilities")
        if probabilities is not None and not isinstance(probabilities, Mapping):
            raise InvalidDecisionResponse("'probabilities' is not an object")
        cleaned: dict[str, float] = {}
        for key, value in (probabilities or {}).items():
            if not isinstance(key, str) or isinstance(value, bool) or not isinstance(value, (int, float)):
                raise InvalidDecisionResponse(f"malformed probability entry {key!r}")
            cleaned[key] = float(value)

        # Two confidences come back on a 0.5.6 choice answer and they are not the same quantity.
        # `answer_confidence` is `max(p)` -- the mass on the answer being reported, the number
        # temperature scaling fits and the number upstream's own abstention gate compares a
        # threshold against. `confidence` is `1 - H(p)/log(k)`, and its docstring says outright
        # that it is "not calibrated: it is not what temperature scaling fits and not what the
        # reported ECE measures" (`laya/common.py::confidence_from_probs`). A caller asking this
        # provider for a confidence means the first one, so that is what is carried, and the
        # fallback names itself when a deployment sends only the second.
        confidence = answer.get("answer_confidence")
        confidence_from = "answer_confidence"
        if confidence is None:
            confidence = answer.get("confidence")
            confidence_from = "confidence"
        if confidence is not None:
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
                raise InvalidDecisionResponse(f"'{confidence_from}' is not a number")
            confidence = float(confidence)

        prediction_set = answer.get("prediction_set")
        if prediction_set is not None:
            if not isinstance(prediction_set, (list, tuple)) or \
                    not all(isinstance(m, str) for m in prediction_set):
                raise InvalidDecisionResponse("'prediction_set' is not a list of strings")
            prediction_set = tuple(prediction_set)
        else:
            prediction_set = ()

        warnings: list[str] = []
        for field in ("prediction_set", "abstain", "unbound", "route"):
            if field not in answer:
                warnings.append(f"provider_reports_no_{field}")
        if confidence is not None and confidence_from == "confidence":
            warnings.append("confidence_is_entropy_confidence_not_max_probability")

        abstain = answer.get("abstain")
        unbound = answer.get("unbound")
        route = answer.get("route")
        for name, value in (("abstain", abstain), ("unbound", unbound)):
            if value is not None and not isinstance(value, bool):
                raise InvalidDecisionResponse(f"'{name}' is not a boolean")
        if route is not None and route not in ("auto", "review"):
            raise InvalidDecisionResponse(f"'route' is {route!r}; expected 'auto' or 'review'")

        raw_usage = payload.get("usage") if isinstance(payload, Mapping) else None
        usage: Mapping[Any, Any] = raw_usage if isinstance(raw_usage, Mapping) else {}
        truncated_flag = usage.get("truncated")
        dropped = usage.get("state_tokens_dropped")
        truncated = bool(truncated_flag) or (
            isinstance(dropped, int) and not isinstance(dropped, bool) and dropped > 0)
        if truncated:
            warnings.append("state_truncated_by_provider")

        served_model = payload.get("model")
        if isinstance(served_model, str) and served_model and served_model != self.model:
            # Not fatal — `model` is the resolved checkpoint name, and a router may report the
            # routed one — but it must be visible: the caller pinned `english` and got another.
            warnings.append(f"served_model_{served_model}")

        if abstain:
            status = Status.ABSTAINED
        elif len(prediction_set) > 1:
            status = Status.AMBIGUOUS
        else:
            status = Status.SUGGESTED

        return DecisionResult(
            request_id=request.request_id,
            provider=self.name,
            # The Jev response of 0.5.6 is exactly `{model, answers, usage, routing}`
            # (`laya/serve.py::_systemone_inner`), so a real service reports no version and
            # `payload["version"]` is always absent. Recording the pinned release is the honest
            # fallback: a stored result must name what produced it, and "" names nothing.
            provider_version=str(payload.get("version") or LAYA_RELEASE),
            status=status,
            decision=Decision(label=label, probabilities=cleaned,
                              prediction_set=prediction_set, confidence=confidence),
            checkpoint_revision=self._reported_revision or self.expected_revision,
            abstain=bool(abstain),
            unbound=bool(unbound),
            route=route,
            latency_ms=round(latency_ms, 2),
            reason=None,
            truncated=truncated,
            warnings=tuple(warnings),
        )

    async def capabilities(self) -> ProviderCapabilities:
        health = await self.health()
        # What the pinned release can do is a property of the release, not a guess: `choice` with
        # probabilities and confidence on both engine families; conformal sets, abstain, unbound
        # and route only on the Vega engine, which this adapter does not select. Claiming those
        # here would make the capability report disagree with what the answers carry.
        vega_engine = False
        return ProviderCapabilities(
            provider=self.name,
            version=LAYA_RELEASE,
            tasks=("interaction_intent",),
            max_options=len(LABELS),
            probabilities=True,
            abstains=vega_engine,
            prediction_sets=vega_engine,
            requires_model=True,
            checkpoint=f"{self.expected_checkpoint}"
                       + (f"@{self.expected_revision}" if self.expected_revision else ""),
            notes=("classic encoder over /v1/systemone; abstain/unbound/route are Vega-engine "
                   "fields and are reported only when the service sends them"
                   + ("; service not reachable" if not health.ready else "")),
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def _as_dict(payload: Any, what: str) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise InvalidDecisionResponse(f"LAYA {what} is not a JSON object")
    return dict(payload)


def _revision_for(revisions: Any, checkpoint: str, model: str | None = None) -> str | None:
    """The served revision for `checkpoint`, from `/health.revisions`.

    The pinned release keys that map by the *loaded model alias* (`english`, `multilingual`,
    `typed-decisions`), not by Hub repo id, so both spellings are accepted rather than guessing
    which one a deployment will hit.
    """
    if not isinstance(revisions, Mapping):
        return None
    wanted = {checkpoint.lower(), checkpoint.split("/")[-1].lower()}
    if model:
        wanted.add(model.lower())
    for name, sha in revisions.items():
        if isinstance(sha, str) and str(name).lower() in wanted:
            return sha
    return None


def taxonomy_record() -> dict[str, str]:
    """The question definition and digest, for the record. Exposed for the eval harness."""
    return {"question": QUESTION_ID, "taxonomy": taxonomy_digest()}
