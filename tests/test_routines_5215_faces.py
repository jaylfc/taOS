"""Review points outside the store: a vanished destination is a failed backup,
a failed cleanup is not a done index, a never-happening schedule is refused."""
from __future__ import annotations

import os
import shutil
from types import SimpleNamespace

import pytest

from tinyagentos import data_snapshot
from tinyagentos.data_snapshot import SnapshotError, snapshot_data_dir_strict
from tinyagentos.knowledge_ingest import IngestPipeline
from tinyagentos.knowledge_store import KnowledgeStore
from tinyagentos.memory_index import reindex_unindexed

pytestmark = pytest.mark.asyncio


def _data(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "a.txt").write_text("a")
    return data


async def test_a_vanished_copy_is_not_a_good_backup(tmp_path, monkeypatch):
    data = _data(tmp_path)
    real = shutil.copy2

    def copy_then_lose(src, dst, **kw):
        real(src, dst, **kw)
        os.unlink(dst)
        raise FileNotFoundError(2, "gone", os.fspath(dst))

    monkeypatch.setattr(data_snapshot.shutil, "copy2", copy_then_lose)
    with pytest.raises(SnapshotError):
        snapshot_data_dir_strict(data)


async def test_a_backup_folder_gone_after_the_last_copy_fails(tmp_path, monkeypatch):
    data = _data(tmp_path)
    real = shutil.copy2

    def copy_then_remove_folder(src, dst, **kw):
        real(src, dst, **kw)
        shutil.rmtree(dst.parent)

    monkeypatch.setattr(data_snapshot.shutil, "copy2", copy_then_remove_folder)
    with pytest.raises(SnapshotError):
        snapshot_data_dir_strict(data)


@pytest.mark.parametrize("answer", [500, "raises"])
async def test_a_failed_cleanup_is_not_recorded_as_done(tmp_path, answer):
    store = KnowledgeStore(tmp_path / "k.db", media_dir=tmp_path / "media")
    await store.init()
    try:
        item_id = await store.add_item(
            source_type="article", source_url="https://example.com/a", title="T",
            author="", content="words", summary="", categories=[], tags=[],
            metadata={}, status="ready", monitor={}, user_id="")

        async def post(url, json=None, timeout=None):  # noqa: A002
            if url.endswith("/delete-chunk"):
                if answer == "raises":
                    raise OSError("connection refused")
                return SimpleNamespace(status_code=answer, raise_for_status=lambda: None)
            return SimpleNamespace(status_code=200, raise_for_status=lambda: None)

        http = SimpleNamespace(post=post)
        pipeline = IngestPipeline(
            store=store, http_client=http, fetch_client=http, notifications=None,
            category_engine=None, qmd_base_url="http://qmd", llm_base_url="")
        out = await reindex_unindexed(pipeline, store)
        meta = (await store.get_item(item_id))["metadata"]
        assert (out["status"], "embedded_hash" in meta) == ("failed", False), out
    finally:
        await store.close()


@pytest.mark.parametrize("answer", [400, 404])
async def test_a_qmd_that_cannot_clear_by_path_does_not_fail_every_run(tmp_path, answer):
    # 404: no delete-chunk at all; 400: an older qmd that clears by hash only.
    store = KnowledgeStore(tmp_path / "k.db", media_dir=tmp_path / "media")
    await store.init()
    try:
        await store.add_item(
            source_type="article", source_url="https://example.com/a", title="T",
            author="", content="words", summary="", categories=[], tags=[],
            metadata={}, status="ready", monitor={}, user_id="")

        async def post(url, json=None, timeout=None):  # noqa: A002
            code = answer if url.endswith("/delete-chunk") else 200
            return SimpleNamespace(status_code=code, raise_for_status=lambda: None)

        http = SimpleNamespace(post=post)
        pipeline = IngestPipeline(
            store=store, http_client=http, fetch_client=http, notifications=None,
            category_engine=None, qmd_base_url="http://qmd", llm_base_url="")
        out = await reindex_unindexed(pipeline, store)
        assert out["status"] == "ok", out
    finally:
        await store.close()


NEVER = "0 0 31 2 *"


async def test_create_refuses_a_schedule_that_never_happens(client):
    resp = await client.post("/api/tasks", json={
        "name": "n", "schedule": NEVER, "command": "create_backup"})
    assert resp.status_code == 400 and "invalid schedule" in resp.json()["error"], resp.text


async def test_change_refuses_a_schedule_that_never_happens(client):
    made = (await client.post("/api/tasks", json={
        "name": "n", "schedule": "0 2 * * *", "command": "create_backup"})).json()
    resp = await client.put(f"/api/tasks/{made['id']}", json={"schedule": NEVER})
    assert resp.status_code == 400 and "invalid schedule" in resp.json()["error"], resp.text
    assert (await client.get(f"/api/tasks/{made['id']}")).json()["schedule"] == "0 2 * * *"
