"""Workflow 12 — backup and restore through the command a person actually runs."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.reality.model import RuntimeIdentity
from core.schema.intervention import Config
from store.reality_store import RealityStore

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import noema_backup  # noqa: E402


@pytest.fixture()
def store_dir(tmp_path):
    path = tmp_path / "store"
    store = RealityStore(str(path))
    adapter = FakeModel()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                     engine="cpu"))
    m = engine.model_identity()
    cfg = Config(model_id=m.id, model_revision=m.revision, tokenizer_hash=m.tokenizer_hash,
                 precision="float32")
    store.put(engine.run(BranchRequest(conversation_id="c1", prompt="hi", config=cfg,
                                       max_new_tokens=3)).reality)
    store.close()
    return path


def test_backup_then_verify_then_restore_round_trip(store_dir, tmp_path, capsys):
    assert noema_backup.main(["backup", "--store", str(store_dir), "--to", str(tmp_path / "b")]) == 0
    assert json.loads(capsys.readouterr().out)["files"] >= 1

    assert noema_backup.main(["verify", "--from", str(tmp_path / "b")]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    assert noema_backup.main(["restore", "--from", str(tmp_path / "b"),
                              "--store", str(tmp_path / "restored")]) == 0
    restored = RealityStore(str(tmp_path / "restored"))
    assert restored.count() == 1


def test_restoring_over_a_live_store_needs_force(store_dir, tmp_path, capsys):
    noema_backup.main(["backup", "--store", str(store_dir), "--to", str(tmp_path / "b")])
    capsys.readouterr()
    code = noema_backup.main(["restore", "--from", str(tmp_path / "b"), "--store", str(store_dir)])
    assert code == noema_backup.EXIT_REFUSED
    assert "RESTORE_REFUSED" in capsys.readouterr().err


def test_a_tampered_backup_is_refused_by_verify(store_dir, tmp_path, capsys):
    noema_backup.main(["backup", "--store", str(store_dir), "--to", str(tmp_path / "b")])
    capsys.readouterr()
    victim = tmp_path / "b" / "index.sqlite3"
    data = bytearray(victim.read_bytes())
    data[-1] ^= 0xFF
    victim.write_bytes(bytes(data))
    assert noema_backup.main(["verify", "--from", str(tmp_path / "b")]) == noema_backup.EXIT_REFUSED


def test_location_reports_where_the_store_is(store_dir, capsys):
    assert noema_backup.main(["location", "--store", str(store_dir)]) == 0
    assert json.loads(capsys.readouterr().out)["exists"] is True
