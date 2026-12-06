"""Durable checkpoint fidelity, measured in a **separate interpreter**.

This is the test that decides whether NOEMA is allowed to advertise `kv_cache` checkpoints.
Phase 0.85 refused the capability because no evidence of restore fidelity existed; refusing
was correct then and this file is what changes it. It is deliberately not an in-process
round-trip: `copy.deepcopy` of a live cache already works in-process, so a test that passes
that way proves nothing about durability. Durability means **the bytes outlive the process
that wrote them**.

What is asserted, in order:

1. `save_checkpoint(kind="kv_cache")` produces bytes, and the envelope's JSON header is
   readable without torch.
2. A fresh Python process loads those bytes and reconstructs a cache of the recorded shape.
3. Continuing from the restored cache yields **exactly** the tokens of a clean recompute
   over the same prompt in the same fresh process.
4. Corruption is refused rather than absorbed: a flipped byte, a truncated payload, a wrong
   dtype, a wrong position and a mislabelled kind each raise, and none of them falls back
   to silent recomputation.
5. `metadata_only` refuses to restore, because it carries no bytes.

The comparison in (3) is the real claim. Everything else is a guard around it.
"""

from __future__ import annotations

import pytest

# Optional-infrastructure guard: a missing optional dependency is a skip with a reason,
# never a failure.
# See docs/IMPLEMENTATION_DEFERRED_WORK.md for the corresponding deferred item.
pytest.importorskip(
    "torch",
    reason="PyTorch is not installed and must not be; real-model checks are BLOCKED_EXTERNAL (DW-EXTERNAL)")

import json
import subprocess
import sys
import textwrap
from pathlib import Path

from adapters.hf_hooks import HFHooksAdapter
from core.schema.intervention import Config

pytestmark = pytest.mark.real

PROMPT = "The capital of France is"
MAX_NEW = 6

#: The child process runs the *restore* half. It must not import anything from this test
#: module, and it must build the adapter from scratch, so nothing can leak through a
#: module-level fixture.
CHILD = textwrap.dedent(
    """
    import json, sys

    from adapters.hf_hooks import HFHooksAdapter
    from core.schema.intervention import Config

    payload_path, prompt, max_new, expect_text = sys.argv[1:5]
    payload = open(payload_path, "rb").read()

    adapter = HFHooksAdapter(model_id="gpt2").load()
    config = Config(model_id=adapter.model_id, model_revision="main",
                    tokenizer_hash=adapter.tokenizer_hash, precision="float32")
    prompt_ids = adapter.encode(prompt)

    restored = adapter.load_checkpoint(payload, kind="kv_cache",
                                      expect_position=len(prompt_ids),
                                      expect_config_hash=config.config_hash)

    # Continue from the restored cache exactly as the engine would.
    generated, final, _steps = adapter.generate(
        prompt_ids, config, max_new_tokens=int(max_new),
        cache=restored.clone(), on_token=None)

    # And a clean recompute in the same process, as the control.
    clean, _f, _s = adapter.generate(prompt_ids, config, max_new_tokens=int(max_new),
                                     cache=None, on_token=None)

    print(json.dumps({
        "restored_tokens": generated,
        "clean_tokens": clean,
        "restored_len": restored.position,
        "restored_seq_len": restored.past_key_values.get_seq_length(),
        "final_len": final.past_key_values.get_seq_length(),
        "text": adapter.decode(generated),
        "expect_text": expect_text,
        "model_id": adapter.model_id,
    }))
    """
)


@pytest.fixture(scope="module")
def adapter() -> HFHooksAdapter:
    try:
        return HFHooksAdapter(model_id="gpt2").load()
    except Exception as exc:  # noqa: BLE001 - missing weights are a skip, not a failure
        pytest.skip(f"gpt2 not available locally: {exc}")


@pytest.fixture(scope="module")
def config(adapter) -> Config:
    return Config(model_id=adapter.model_id, model_revision="main",
                  tokenizer_hash=adapter.tokenizer_hash, precision="float32")


def _prefill(adapter: HFHooksAdapter, config: Config):
    prompt_ids = adapter.encode(PROMPT)
    checkpoint = adapter.prefill(prompt_ids, config)
    return prompt_ids, checkpoint


def _run_child(tmp_path: Path, payload: bytes, expect_text: str) -> dict:
    path = tmp_path / "checkpoint.bin"
    path.write_bytes(payload)
    proc = subprocess.run(
        [sys.executable, "-c", CHILD, str(path), PROMPT, str(MAX_NEW), expect_text],
        capture_output=True, text=True, timeout=600,
    )
    assert proc.returncode == 0, f"child failed:\n{proc.stdout}\n{proc.stderr}"
    # The adapter prints a tqdm "Loading weights" line to stderr; stdout is one JSON object.
    return json.loads(proc.stdout.strip().splitlines()[-1])


# --------------------------------------------------------------------------- #
# 1. The envelope is self-describing
# --------------------------------------------------------------------------- #
def test_kv_checkpoint_header_is_readable_without_torch(adapter, config):
    _ids, checkpoint = _prefill(adapter, config)
    payload = adapter.save_checkpoint(checkpoint, kind="kv_cache")

    assert payload, "kv_cache save produced no bytes"
    header_len = int.from_bytes(payload[:4], "little")
    header = json.loads(payload[4:4 + header_len].decode())

    assert header["format"] == "noema.checkpoint/1"
    assert header["kind"] == "kv_cache"
    assert header["position"] == checkpoint.position
    assert header["config_hash"] == config.config_hash
    assert header["context_digest"] == checkpoint.context_digest
    assert header["dtype"] == "float32"
    assert header["kv"]["layers"] == 12
    assert header["kv"]["heads"] == 12
    assert header["kv"]["head_dim"] == 64
    assert header["kv"]["seq_len"] == checkpoint.position
    # 12 layers x 2 tensors x 12 heads x n x 64 x 4 bytes, plus a small header.
    n = checkpoint.position
    assert len(payload) > 12 * 2 * 12 * n * 64 * 4


def test_metadata_only_carries_no_bytes_and_refuses_restore(adapter, config):
    _ids, checkpoint = _prefill(adapter, config)
    assert adapter.save_checkpoint(checkpoint, kind="metadata_only") == b""

    with pytest.raises(Exception) as err:
        adapter.load_checkpoint(b"", kind="metadata_only")
    assert "no cache bytes" in str(err.value)


def test_hidden_checkpoint_round_trips_without_a_cache(adapter, config):
    """A `hidden` checkpoint restores its recorded identity but holds no KV state."""
    prompt_ids = adapter.encode(PROMPT + " Paris")
    checkpoint = adapter.prefill(prompt_ids, config)
    payload = adapter.save_checkpoint(checkpoint, kind="hidden")
    restored = adapter.load_checkpoint(payload, kind="hidden")

    assert restored.position == checkpoint.position
    assert restored.config_hash == checkpoint.config_hash
    assert restored.context_digest == checkpoint.context_digest
    # The honest part: no cache came back, so this cannot continue a branch.
    assert restored.past_key_values is None


# --------------------------------------------------------------------------- #
# 2 + 3. A fresh process restores, continues, and matches a clean recompute
# --------------------------------------------------------------------------- #
def test_fresh_process_restore_continues_identically(adapter, config, tmp_path):
    prompt_ids, checkpoint = _prefill(adapter, config)
    payload = adapter.save_checkpoint(checkpoint, kind="kv_cache")

    # The control: what this process produces without any checkpoint.
    expected, _final, _steps = adapter.generate(prompt_ids, config,
                                                max_new_tokens=MAX_NEW, cache=None)
    expected_text = adapter.decode(expected)

    result = _run_child(tmp_path, payload, expected_text)

    assert result["model_id"] == "gpt2"
    assert result["restored_len"] == len(prompt_ids)
    assert result["restored_seq_len"] == len(prompt_ids)
    assert result["restored_tokens"] == expected, (
        f"restored continuation diverged:\n  restored {result['restored_tokens']}\n"
        f"  clean    {expected}")
    assert result["clean_tokens"] == expected
    assert result["text"] == expected_text
    assert result["final_len"] == len(prompt_ids) + MAX_NEW


def test_restored_cache_can_be_cropped_and_reused(adapter, config, tmp_path):
    """A fork from an earlier point: restore, crop to the request, continue exactly."""
    prompt_ids = adapter.encode(PROMPT)
    longer = prompt_ids
    checkpoint = adapter.prefill(longer, config)
    # Extend the cache by decoding, so it covers more than the request will ask for.
    generated, extended, _ = adapter.generate(longer, config, max_new_tokens=4,
                                              cache=checkpoint)
    assert extended.past_key_values.get_seq_length() == len(longer) + len(generated)

    payload = adapter.save_checkpoint(extended, kind="kv_cache")
    path = tmp_path / "cropped.bin"
    path.write_bytes(payload)

    script = textwrap.dedent(
        f"""
        import json
        from adapters.hf_hooks import HFHooksAdapter
        from core.schema.intervention import Config

        adapter = HFHooksAdapter(model_id="gpt2").load()
        config = Config(model_id=adapter.model_id, model_revision="main",
                        tokenizer_hash=adapter.tokenizer_hash, precision="float32")
        prompt_ids = adapter.encode({PROMPT!r})
        payload = open({str(path)!r}, "rb").read()
        restored = adapter.load_checkpoint(payload, kind="kv_cache")
        before = restored.past_key_values.get_seq_length()
        cropped = restored.truncate(len(prompt_ids))
        after = cropped.past_key_values.get_seq_length()
        reused, _f, _s = adapter.generate(prompt_ids, config, max_new_tokens={MAX_NEW},
                                          cache=cropped.clone())
        clean, _c, _t = adapter.generate(prompt_ids, config, max_new_tokens={MAX_NEW},
                                         cache=None)
        print(json.dumps({{"before": before, "after": after, "reused": reused,
                           "clean": clean}}))
        """
    )
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                          timeout=600)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    result = json.loads(proc.stdout.strip().splitlines()[-1])

    assert result["before"] == len(longer) + len(generated)
    assert result["after"] == len(prompt_ids)
    assert result["reused"] == result["clean"], (
        f"cropped reuse diverged: {result['reused']} != {result['clean']}")


# --------------------------------------------------------------------------- #
# 4. Corruption and mismatch are refused, never absorbed
# --------------------------------------------------------------------------- #
def _mutate_header(payload: bytes, **changes) -> bytes:
    header_len = int.from_bytes(payload[:4], "little")
    header = json.loads(payload[4:4 + header_len].decode())
    header.update(changes)
    new = json.dumps(header, sort_keys=True).encode()
    return len(new).to_bytes(4, "little") + new + payload[4 + header_len:]


def test_flipped_payload_byte_is_refused(adapter, config):
    _ids, checkpoint = _prefill(adapter, config)
    payload = bytearray(adapter.save_checkpoint(checkpoint, kind="kv_cache"))
    payload[-100] ^= 0xFF

    with pytest.raises(Exception):
        adapter.load_checkpoint(bytes(payload), kind="kv_cache")


def test_truncated_payload_is_refused(adapter, config):
    _ids, checkpoint = _prefill(adapter, config)
    payload = adapter.save_checkpoint(checkpoint, kind="kv_cache")

    with pytest.raises(Exception):
        adapter.load_checkpoint(payload[: len(payload) // 2], kind="kv_cache")

    with pytest.raises(Exception):
        adapter.load_checkpoint(b"\x01\x02", kind="kv_cache")

    with pytest.raises(Exception):
        adapter.load_checkpoint(b"", kind="kv_cache")


def test_kind_mislabelled_is_refused(adapter, config):
    _ids, checkpoint = _prefill(adapter, config)
    payload = adapter.save_checkpoint(checkpoint, kind="kv_cache")

    with pytest.raises(Exception) as err:
        adapter.load_checkpoint(payload, kind="hidden")
    assert "written as" in str(err.value)


def test_wrong_dtype_is_refused(adapter, config):
    _ids, checkpoint = _prefill(adapter, config)
    payload = adapter.save_checkpoint(checkpoint, kind="kv_cache")

    with pytest.raises(Exception) as err:
        adapter.load_checkpoint(_mutate_header(payload, dtype="float16"), kind="kv_cache")
    assert "dtype" in str(err.value)


def test_wrong_position_and_digests_are_refused(adapter, config):
    prompt_ids, checkpoint = _prefill(adapter, config)
    payload = adapter.save_checkpoint(checkpoint, kind="kv_cache")

    with pytest.raises(Exception):
        adapter.load_checkpoint(payload, kind="kv_cache",
                                expect_position=len(prompt_ids) + 3)
    with pytest.raises(Exception):
        adapter.load_checkpoint(payload, kind="kv_cache", expect_config_hash="sha256:00")
    with pytest.raises(Exception):
        adapter.load_checkpoint(payload, kind="kv_cache", expect_context_digest="sha256:00")


def test_header_claiming_more_positions_than_tensors_hold_is_refused(adapter, config):
    """The shape guard: a header that disagrees with the tensors is corrupt, not close."""
    _ids, checkpoint = _prefill(adapter, config)
    payload = adapter.save_checkpoint(checkpoint, kind="kv_cache")

    with pytest.raises(Exception) as err:
        adapter.load_checkpoint(_mutate_header(payload, position=checkpoint.position + 7),
                                kind="kv_cache")
    assert "positions" in str(err.value)


def test_another_models_checkpoint_is_refused(adapter, config):
    _ids, checkpoint = _prefill(adapter, config)
    payload = adapter.save_checkpoint(checkpoint, kind="kv_cache")

    with pytest.raises(Exception) as err:
        adapter.load_checkpoint(_mutate_header(payload, model_id="gpt2-large"),
                                kind="kv_cache")
    assert "belongs to" in str(err.value)
