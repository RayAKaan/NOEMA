"""Phase 1.15 — serving, readiness, logs, backup and restore."""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import pytest

from adapters.fakemodel import FakeModel
from api.readiness import assess
from core.engine import BranchRequest, Engine
from core.observability import accept_request_id, configure, new_request_id, record, render, scrub
from core.reality.model import RuntimeIdentity
from core.schema.intervention import Config
from store.backup import (
    MANIFEST_NAME,
    BackupError,
    RestoreRefused,
    backup,
    restore,
    verify,
)
from store.reality_store import RealityStore

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import noema_serve  # noqa: E402


@pytest.fixture()
def populated(tmp_path):
    store = RealityStore(str(tmp_path / "store"))
    adapter = FakeModel()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                     engine="cpu"))
    m = engine.model_identity()
    cfg = Config(model_id=m.id, model_revision=m.revision, tokenizer_hash=m.tokenizer_hash,
                 precision="float32")
    for i in range(3):
        store.put(engine.run(BranchRequest(conversation_id="c1", prompt=f"hello {i}",
                                           config=cfg, max_new_tokens=4)).reality)
    return tmp_path / "store", store


# ------------------------------------------------------------------- serving
def test_the_default_plan_binds_loopback_and_needs_no_auth():
    plan = noema_serve.resolve_plan()
    assert plan.host == "127.0.0.1"
    assert plan.requires_auth is False
    assert plan.network_reachable is False


def test_the_plan_uses_the_factory_flag_because_there_is_no_module_level_app():
    plan = noema_serve.resolve_plan()
    assert "api.app:create_app" in plan.argv
    assert "--factory" in plan.argv


def test_binding_a_network_interface_without_a_token_is_refused():
    with pytest.raises(ValueError) as excinfo:
        noema_serve.resolve_plan(host="0.0.0.0")
    assert "authentication" in str(excinfo.value)


def test_binding_a_network_interface_with_a_token_is_allowed_and_warned():
    plan = noema_serve.resolve_plan(host="0.0.0.0", token="s3cret")
    assert plan.requires_auth is True
    assert plan.network_reachable is True
    assert any("token" in w for w in plan.warnings)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", ""])
def test_loopback_recognition(host):
    assert noema_serve.is_loopback(host)


@pytest.mark.parametrize("host", ["0.0.0.0", "10.0.0.5", "example.com"])
def test_non_loopback_recognition(host):
    assert not noema_serve.is_loopback(host)


def test_a_port_out_of_range_is_refused():
    with pytest.raises(ValueError):
        noema_serve.resolve_plan(port=70000)


def test_the_static_root_is_where_index_html_actually_is(tmp_path):
    """The committed index.html is at web/, and it loads /dist/noema.js. Passing web/dist must
    resolve to web/ rather than serving a directory with no entry point."""
    (tmp_path / "web" / "dist").mkdir(parents=True)
    (tmp_path / "web" / "index.html").write_text("<html></html>")
    assert noema_serve.resolve_static_root(str(tmp_path / "web" / "dist")) == str(tmp_path / "web")
    assert noema_serve.resolve_static_root(str(tmp_path / "web")) == str(tmp_path / "web")
    assert noema_serve.resolve_static_root(str(tmp_path / "nowhere")) is None


def test_the_plan_says_when_the_frontend_is_not_built(tmp_path):
    plan = noema_serve.resolve_plan(web_dist=str(tmp_path / "nope"))
    assert plan.static_dir is None
    assert any("no built frontend" in w for w in plan.warnings)


def test_print_plan_serves_nothing_and_exits_zero(capsys):
    assert noema_serve.main(["--print-plan"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["factory"] == "api.app:create_app"


def test_a_refused_bind_exits_with_the_refusal_code(capsys):
    assert noema_serve.main(["--host", "0.0.0.0"]) == noema_serve.EXIT_REFUSED
    assert "authentication" in capsys.readouterr().err


# ----------------------------------------------------------------- readiness
def test_a_healthy_writable_server_is_ready():
    assert assess(store_ok=True, store_detail="ok", writable=True, migration_ok=True,
                  adapter_ok=True).ready


def test_a_read_only_server_is_ready_and_says_why():
    report = assess(store_ok=True, store_detail="legacy", writable=False, migration_ok=True,
                    adapter_ok=True)
    assert report.ready is True
    assert any("read-only" in r for r in report.reasons)


def test_a_missing_store_is_not_ready():
    report = assess(store_ok=False, store_detail="no such directory", writable=True,
                    migration_ok=True, adapter_ok=True)
    assert not report.ready
    assert "no such directory" in report.reasons[0]


def test_an_incomplete_migration_is_reported_not_hidden():
    report = assess(store_ok=True, store_detail="ok", writable=True, migration_ok=False,
                    adapter_ok=True)
    assert not report.ready and "migration" in report.reasons[0]


# ---------------------------------------------------------------------- logs
def test_a_request_id_is_accepted_only_when_it_is_well_formed():
    good, accepted = accept_request_id("abc12345")
    assert accepted and good == "abc12345"
    bad, accepted = accept_request_id("has spaces")
    assert not accepted and bad != "has spaces" and len(bad) == 32


def test_a_generated_request_id_is_unique():
    assert len({new_request_id() for _ in range(200)}) == 200


def test_sensitive_fields_are_redacted_at_any_depth():
    assert scrub({"prompt": "secret"})["prompt"] == "[redacted]"
    assert scrub({"nested": {"authorization": "Bearer x"}})["nested"]["authorization"] == \
        "[redacted]"


def test_a_record_is_one_line_of_json():
    line = render(record("branch.completed", request_id="abc12345", prompt="hi", tokens=7))
    assert "\n" not in line
    parsed = json.loads(line)
    assert parsed["event"] == "branch.completed"
    assert parsed["request_id"] == "abc12345"
    assert parsed["prompt"] == "[redacted]"
    assert parsed["tokens"] == 7


def test_user_fields_cannot_overwrite_reserved_keys():
    """`ts` is reserved by the formatter; a caller passing one must not be able to rewrite it."""
    parsed = json.loads(render(record("x", ts=0)))
    assert parsed["ts"] != 0
    assert parsed["ctx_ts"] == 0


def test_the_formatter_emits_json(caplog):
    logger = configure("INFO")
    handler = next(h for h in logger.handlers if isinstance(h.formatter, object))
    parsed = json.loads(handler.formatter.format(
        logging.LogRecord("noema", logging.INFO, __file__, 1, "branch.completed", None, None)))
    assert parsed["event"] == "branch.completed"
    assert parsed["level"] == "info"


# -------------------------------------------------------------------- backup
def test_a_backup_copies_every_reality_and_records_digests(populated, tmp_path):
    store_dir, store = populated
    manifest = backup(store_dir, tmp_path / "backup")
    assert manifest["file_count"] == len(manifest["files"])
    assert any(f["path"] == "index.sqlite3" for f in manifest["files"])
    assert all(len(f["sha256"]) == 64 for f in manifest["files"])
    verify(tmp_path / "backup")


def test_a_restored_store_reads_back_the_same_realities(populated, tmp_path):
    store_dir, store = populated
    original = store.count()
    backup(store_dir, tmp_path / "backup")
    restore(tmp_path / "backup", tmp_path / "restored")
    copy = RealityStore(str(tmp_path / "restored"))
    assert copy.count() == original
    assert {r.reality_id for r in copy.all()} == {r.reality_id for r in store.all()}


def test_restore_refuses_to_overwrite_a_live_store(populated, tmp_path):
    store_dir, _ = populated
    backup(store_dir, tmp_path / "backup")
    with pytest.raises(RestoreRefused):
        restore(tmp_path / "backup", store_dir)


def test_restore_is_allowed_onto_an_empty_directory(populated, tmp_path):
    store_dir, _ = populated
    backup(store_dir, tmp_path / "backup")
    restore(tmp_path / "backup", tmp_path / "empty-target")
    assert (tmp_path / "empty-target" / "index.sqlite3").exists()


def test_a_tampered_backup_fails_verification(populated, tmp_path):
    store_dir, _ = populated
    backup(store_dir, tmp_path / "backup")
    victim = tmp_path / "backup" / "index.sqlite3"
    payload = bytearray(victim.read_bytes())
    payload[-1] ^= 0xFF
    victim.write_bytes(bytes(payload))
    with pytest.raises(BackupError) as excinfo:
        verify(tmp_path / "backup")
    assert any("checksum" in problem for problem in excinfo.value.context["problems"])


def test_a_directory_without_a_manifest_is_not_a_backup(tmp_path):
    (tmp_path / "not-a-backup").mkdir()
    with pytest.raises(BackupError):
        verify(tmp_path / "not-a-backup")


def test_backing_up_a_missing_store_is_refused(tmp_path):
    with pytest.raises(BackupError):
        backup(tmp_path / "nope", tmp_path / "out")


def test_the_manifest_is_written_last_so_an_interrupted_backup_is_refused(
        populated, tmp_path):
    store_dir, _ = populated
    backup(store_dir, tmp_path / "backup")
    (tmp_path / "backup" / MANIFEST_NAME).unlink()
    with pytest.raises(BackupError):
        verify(tmp_path / "backup")
