"""The store's one SQLite connection is shared by FastAPI worker threads."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.reality.model import RuntimeIdentity
from core.schema.intervention import Config
from store.reality_store import RealityStore


def test_parallel_reads_and_writes_are_serialised_on_the_shared_connection(tmp_path) -> None:
    engine = Engine(FakeModel(), runtime=RuntimeIdentity(
        adapter="fakemodel", version="0.1.0", engine="cpu"))
    model = engine.model_identity()
    config = Config(model_id=model.id, model_revision=model.revision,
                    tokenizer_hash=model.tokenizer_hash, precision="float32")
    store = RealityStore(tmp_path / "store")
    try:
        root = engine.run(BranchRequest(
            conversation_id="shared", prompt="root", config=config,
            max_new_tokens=4)).reality
        store.put(root)
        children = [
            engine.run(BranchRequest(
                conversation_id="shared", prompt=f"child {index}", config=config,
                max_new_tokens=4)).reality
            for index in range(8)
        ]

        barrier = threading.Barrier(len(children))

        def worker(child) -> BaseException | None:
            barrier.wait()
            try:
                store.put(child)
                for _ in range(25):
                    assert store.get(root.reality_id).reality_id == root.reality_id
                    assert store.conversation("shared")
                    assert store.count() >= 1
            except BaseException as error:  # noqa: BLE001 - returned to the asserting thread
                return error
            return None

        with ThreadPoolExecutor(max_workers=len(children)) as pool:
            outcomes = list(pool.map(worker, children))
        assert outcomes == [None] * len(children)
        assert store.count() == 1 + len(children)
    finally:
        store.close()
