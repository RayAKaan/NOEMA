"""Throwaway API entrypoint for the visual-regression command.

Reality ids are time-ordered random ids in production. Their random suffix changes the graph's
tie-break order, which moves nodes between captures. This wrapper is used only by
``tools/visual_regression.py`` and replaces the id generator before the app imports it. No
production module reads an environment flag or changes behaviour.
"""
from __future__ import annotations

import itertools

import core.engine as engine
import core.fanout as fanout
import core.reality.model as model

_counter = itertools.count(1)


def _deterministic_id(prefix: str) -> str:
    return f"{prefix}_{next(_counter):013d}0000000000"


model.new_id = _deterministic_id
engine.new_id = _deterministic_id
fanout.new_id = _deterministic_id

from api.app import create_app  # noqa: E402 - patch ids before the app is constructed

app = create_app()
