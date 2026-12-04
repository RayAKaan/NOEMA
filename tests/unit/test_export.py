"""Phase 1.16 / workflow I — export containment.

Export is the only feature that puts NOEMA's stored content into a file the user will open
elsewhere, so these tests are about what a hostile *title* or a hostile *completion* can do.
"""
from __future__ import annotations

import json
import os

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.export import conversation_to_json, conversation_to_markdown, fence, safe_filename
from core.reality.model import RuntimeIdentity
from core.schema.intervention import Config


@pytest.fixture(scope="module")
def realities():
    engine = Engine(FakeModel(), runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                         engine="cpu"))
    m = engine.model_identity()
    cfg = Config(model_id=m.id, model_revision=m.revision, tokenizer_hash=m.tokenizer_hash,
                 precision="float32")
    return [engine.run(BranchRequest(conversation_id="c1", prompt="hello", config=cfg,
                                     max_new_tokens=4)).reality]


@pytest.mark.parametrize("title", [
    "../../etc/passwd",
    "..\\..\\windows\\system32",
    "/absolute/path",
    "conversation/with/slashes",
    "nul\x00byte",
    ".hidden",
    "",
    "..",
    "-rf",
])
def test_a_title_cannot_escape_its_directory(title):
    name = safe_filename(title)
    assert "/" not in name and "\\" not in name and "\x00" not in name
    assert not name.startswith(".")
    assert os.path.basename(name) == name
    assert name.endswith(".json")


def test_a_very_long_title_is_bounded():
    assert len(safe_filename("a" * 500)) <= 85


def test_accents_are_folded_rather_than_dropped():
    assert safe_filename("Ética y política") == "Etica-y-politica.json"


def test_a_completion_cannot_close_its_own_fence():
    hostile = "text ``` then ````` done"
    fenced = fence(hostile)
    first_line = fenced.splitlines()[0]
    assert len(first_line) > 3                    # grew past the default fence
    assert hostile not in first_line


def test_markdown_says_simulated_output_is_simulated(realities):
    text = conversation_to_markdown("t", realities)
    assert "simulated, not a language model" in text


def test_markdown_carries_the_record_not_only_the_text(realities):
    text = conversation_to_markdown("t", realities)
    assert realities[0].reality_id in text
    assert "temperature" in text
    assert "cache" in text


def test_json_export_is_the_record_a_tool_can_read(realities):
    payload = json.loads(conversation_to_json("t", realities))
    assert payload["format"] == "noema.conversation/1"
    assert payload["realities"][0]["reality_id"] == realities[0].reality_id


def test_the_export_of_an_empty_conversation_is_valid_not_empty(realities):
    payload = json.loads(conversation_to_json("t", []))
    assert payload["realities"] == []
