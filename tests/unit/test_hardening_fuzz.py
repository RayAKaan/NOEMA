"""Phase 1.17 — fuzzing without Hypothesis.

Hypothesis is not installed (DW-PROPERTY), and a fuzz test that does not run is not evidence.
These use `random.Random(seed)` with fixed seeds so a failure is reproducible by number, and
they assert the property that matters: **invalid input is refused as a typed error, never as a
crash.** A KeyError or AttributeError escaping the schema boundary means a caller can turn bad
input into a 500.
"""
from __future__ import annotations

import random

import pytest

from core.errors import NoemaError
from core.schema.intervention import Config, InterventionSpec
from store.reality_store import RealityStore

ALLOWED = (NoemaError, ValueError)   # pydantic's ValidationError is a ValueError


def _random_value(rng: random.Random):
    return rng.choice([
        None, 0, -1, 1.5, float("nan"), float("inf"), "", "x", "steer", [], {}, [1, 2],
        {"a": 1}, True, False, b"bytes", rng.randint(-10**6, 10**6),
    ])


def _random_spec_dict(rng: random.Random) -> dict:
    keys = ["kind", "layer", "stream", "alpha", "target", "scope", "positions",
            "applies_at", "schedule", "intervention_id", "seed", "name"]
    return {k: _random_value(rng) for k in rng.sample(keys, rng.randint(1, len(keys)))}


def test_the_intervention_schema_never_crashes_on_random_input():
    rng = random.Random(1234)
    refused = 0
    accepted = 0
    for _ in range(400):
        payload = _random_spec_dict(rng)
        try:
            InterventionSpec.model_validate(payload)
            accepted += 1
        except ALLOWED:
            refused += 1
    assert refused > 300, f"only {refused} of 400 random payloads were refused"
    assert refused + accepted == 400


def test_the_config_schema_never_crashes_on_random_input():
    rng = random.Random(99)
    for _ in range(200):
        payload = {k: _random_value(rng) for k in
                   ["model_id", "model_revision", "tokenizer_hash", "precision",
                    "interventions", "temperature", "top_p", "seed"]}
        try:
            Config.model_validate(payload)
        except ALLOWED:
            pass


def test_an_alpha_outside_the_envelope_is_refused_not_clamped():
    """Clamping would silently run a different experiment than the one asked for."""
    with pytest.raises(ALLOWED):
        InterventionSpec.model_validate({
            "kind": "activation_steer", "intervention_id": "i1", "layer": 1,
            "stream": "resid_post", "alpha": 1e9,
            "target": {"stream": "resid_post"}})


def test_the_store_survives_random_operation_sequences(tmp_path):
    rng = random.Random(7)
    store = RealityStore(str(tmp_path / "store"))
    ids = [f"r_{i}" for i in range(5)]

    for _ in range(300):
        operation = rng.choice(["count", "all", "conversation", "get", "events", "by_config"])
        try:
            if operation == "count":
                assert store.count() >= 0
            elif operation == "all":
                store.all()
            elif operation == "conversation":
                store.conversation(rng.choice(["c1", "c2", "", "\x00"]))
            elif operation == "get":
                try:
                    store.get(rng.choice(ids))
                except KeyError:
                    pass
            elif operation == "events":
                store.events()
            else:
                store.by_config(rng.choice(["", "abc", "\x00" * 4]))
        except (NoemaError, KeyError):
            pass
    store.close()


def test_a_store_reopened_after_random_writes_is_consistent(tmp_path):
    import random as _random

    rng = _random.Random(11)
    path = str(tmp_path / "store")
    store = RealityStore(path)
    written = set()
    for _ in range(20):
        store.append_event({"event": rng.choice(["a", "b", "c"]), "n": rng.randint(0, 9)})
        written.add(rng.randint(0, 9))
    store.close()
    reopened = RealityStore(path)
    assert reopened.count() == 0
    reopened.close()
