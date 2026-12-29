"""tsk-phzxwl round 3, second half (lead msg 17389): points 5, 6, a and b.

Kept in a separate module from ``test_routines_phzxwl_round3`` so both stay
under the project's file-size rule. Same red-first shape as the first half:
every refusal carries a control beside it that succeeds.

5 memory_index sets only its own metadata key in one SQL statement (json_set)
  and does not touch updated_at, so a change made meanwhile is not lost.
6 memory_index records a hash of exactly what it embedded and re-indexes an
  item whose words changed since; an embed interrupted by an edit is taken
  again on the next run.
a A handler's sentence reaches the person: stored as the reason of a good run.
b GET runs without a limit answers 50, 1 to 200, and 422 outside that range.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos.scheduler import TaskScheduler
from tinyagentos.scheduler.task_runner import run_due_once, run_task_now

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def scheduler(tmp_path):
    s = TaskScheduler(tmp_path / "scheduler.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def store(tmp_path):
    from tinyagentos.knowledge_store import KnowledgeStore

    s = KnowledgeStore(tmp_path / "knowledge.db", media_dir=tmp_path / "media")
    await s.init()
    yield s
    await s.close()


@pytest.fixture
def app_state(scheduler, tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "dummy.txt").write_text("hello")
    return SimpleNamespace(scheduler=scheduler, data_dir=data_dir)


async def _add_item(store, status, content="some real content here", title="T", **meta):
    return await store.add_item(
        source_type="article", source_url="https://example.com/a", title=title,
        author="", content=content, summary="", categories=[], tags=[],
        metadata=dict(meta), status=status, monitor={}, user_id="",
    )


async def _qmd_ok(url, json=None, timeout=None):  # noqa: A002
    return SimpleNamespace(status_code=200, raise_for_status=lambda: None)


def _pipeline(store, post=_qmd_ok, qmd_url="http://qmd:7832"):
    from tinyagentos.knowledge_ingest import IngestPipeline

    http = SimpleNamespace(post=post)
    return IngestPipeline(
        store=store, http_client=http, fetch_client=http,
        notifications=SimpleNamespace(emit_event=lambda *a, **k: None),
        category_engine=SimpleNamespace(categorise=lambda **k: []),
        qmd_base_url=qmd_url, llm_base_url="",
    )


# -- R3-5: memory_index writes only its own key, in one statement --------------


async def test_indexing_keeps_a_concurrent_metadata_change(store):
    """A change made to the item's metadata while the embed runs is not
    overwritten: indexing sets only its own key, via json_set."""
    from tinyagentos.memory_index import reindex_unindexed

    item = await _add_item(store, "ready")
    pipeline = _pipeline(store)
    real_embed = pipeline._embed

    async def editing_embed(item_id, title, content):
        out = await real_embed(item_id, title, content)
        # The person changes metadata DURING the embed (mid-walk).
        await store.update_item(item_id, metadata={"mine": "keep me"})
        return out

    pipeline._embed = editing_embed
    out = await reindex_unindexed(pipeline, store)
    assert out["status"] == "ok" and out["indexed"] == 1
    row = await store.get_item(item)
    assert row["metadata"].get("mine") == "keep me", (
        "a concurrent metadata change must survive indexing"
    )
    assert row["metadata"].get("embedded_at")


async def test_indexing_does_not_touch_updated_at(store):
    """Indexing is no change of the item: updated_at stays as it was."""
    from tinyagentos.memory_index import reindex_unindexed

    item = await _add_item(store, "ready")
    before = (await store.get_item(item))["updated_at"]
    out = await reindex_unindexed(_pipeline(store), store)
    assert out["status"] == "ok" and out["indexed"] == 1
    after = (await store.get_item(item))["updated_at"]
    assert after == before, "indexing must not bump updated_at"


# -- R3-6: the recorded hash is the hash of TODAY'S words ----------------------


async def test_an_item_changed_after_indexing_is_indexed_again(store):
    """embedded_at alone proved one embed ever happened. The hash of the exact
    words decides: new words are indexed again."""
    from tinyagentos.memory_index import reindex_unindexed

    item = await _add_item(store, "ready", content="first words")
    out = await reindex_unindexed(_pipeline(store), store)
    assert out["indexed"] == 1

    # The person edits the content: the index must follow.
    await store.update_item(item, content="second words, different meaning")
    out = await reindex_unindexed(_pipeline(store), store)
    assert out["status"] == "ok" and out["indexed"] == 1, (
        "changed words must be indexed again"
    )
    # Unchanged a second time: nothing to do.
    out = await reindex_unindexed(_pipeline(store), store)
    assert out["indexed"] == 0


async def test_an_embed_interrupted_by_an_edit_is_taken_again(store):
    """The item changed during the embed: the recorded hash is the old words',
    so the next run takes it again."""
    from tinyagentos.memory_index import reindex_unindexed

    await _add_item(store, "ready", content="first words")

    real_embed = _pipeline(store)._embed
    calls = {"n": 0}

    async def editing_embed(item_id, title, content):
        calls["n"] += 1
        out = await real_embed(item_id, title, content)
        if calls["n"] == 1:
            await store.update_item(item_id, content="changed mid-embed")
        return out

    pipeline = _pipeline(store)
    pipeline._embed = editing_embed
    first = await reindex_unindexed(pipeline, store)
    assert first["status"] == "ok"

    # The words changed mid-embed, so the next run indexes them again.
    second = await reindex_unindexed(pipeline, store)
    assert second["indexed"] == 1
    third = await reindex_unindexed(pipeline, store)
    assert third["indexed"] == 0


# -- R3-a: the handler's sentence reaches the person ---------------------------


async def test_a_good_run_stores_the_handlers_sentence(scheduler, app_state):
    """\"nothing to do\" and \"indexed N items\" must reach the person: stored
    as the reason of the good run."""
    from tinyagentos.scheduler import routine_actions

    task_id = await scheduler.add_task("Say", "* * * * *", "create_backup")
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = 0, next_run = 0 WHERE id = ?",
        (task_id,),
    )
    await scheduler._db.commit()

    real_handler = routine_actions.ACTIONS["create_backup"].handler

    async def talkative(app_state):
        return "backed up 3 folders"

    routine_actions.ACTIONS["create_backup"].handler = talkative
    try:
        dispatched = await run_due_once(app_state, time.time())
    finally:
        routine_actions.ACTIONS["create_backup"].handler = real_handler

    assert dispatched == 1
    runs = await scheduler.list_runs(task_id)
    assert runs[0]["ok"] is True
    assert runs[0]["reason"] == "backed up 3 folders"


async def test_run_now_stores_the_handlers_sentence(scheduler, app_state):
    from tinyagentos.scheduler import routine_actions

    task_id = await scheduler.add_task("Say", "* * * * *", "create_backup")
    real_handler = routine_actions.ACTIONS["create_backup"].handler

    async def talkative(app_state):
        return "nothing to do"

    routine_actions.ACTIONS["create_backup"].handler = talkative
    try:
        outcome = await run_task_now(app_state, task_id)
    finally:
        routine_actions.ACTIONS["create_backup"].handler = real_handler

    assert outcome["status"] == "ok"
    assert outcome["reason"] == "nothing to do"
    runs = await scheduler.list_runs(task_id)
    assert runs[0]["reason"] == "nothing to do"


# -- R3-b: GET runs answers a capped default -----------------------------------


async def test_runs_route_caps_the_default_at_50(client):
    state = client._transport.app.state
    task_id = (await client.post("/api/tasks", json={
        "name": "Many", "schedule": "0 * * * *", "command": "create_backup"})).json()["id"]
    for i in range(60):
        await state.scheduler.record_run(task_id, ok=True, started_at=1000 + i)

    resp = await client.get(f"/api/tasks/{task_id}/runs")
    assert resp.status_code == 200
    assert len(resp.json()) == 50, "the default page is 50"

    # Control: an explicit limit inside 1..200 still works.
    resp = await client.get(f"/api/tasks/{task_id}/runs?limit=5")
    assert resp.status_code == 200 and len(resp.json()) == 5

    # Refusals: 0 and 201 are outside 1..200 -> 422.
    assert (await client.get(f"/api/tasks/{task_id}/runs?limit=0")).status_code == 422
    assert (await client.get(f"/api/tasks/{task_id}/runs?limit=201")).status_code == 422


# -- Controls that must keep passing (guard the guards) ------------------------


async def test_control_a_run_now_still_works_when_no_run_is_open(scheduler, app_state):
    """Control beside R3-1: without a cancel, the same call runs and is ok."""
    task_id = await scheduler.add_task("Quick", "* * * * *", "create_backup")
    outcome = await run_task_now(app_state, task_id)
    assert outcome["status"] == "ok"
    runs = await scheduler.list_runs(task_id)
    assert len(runs) == 1 and runs[0]["ok"] is True


async def test_control_a_valid_schedule_still_recomputes(scheduler):
    """Control beside R3-2: a valid schedule change still moves next_run."""
    task_id = await scheduler.add_task("Fine", "0 2 * * *", "create_backup")
    await scheduler.update_task(task_id, schedule="30 4 * * *")
    task = await scheduler.get_task(task_id)
    assert task["next_run"] is not None


@pytest.mark.parametrize("entries", [("f0", "f1", "f2", "f3"), ("f0", "d1/x", "d2/x", "d3/x")])
def test_a_backup_folder_gone_mid_copy_is_a_failure(tmp_path, monkeypatch, entries):
    """"Not found" is harmless for a file that vanished, never for the backup folder itself."""
    from tinyagentos import data_snapshot

    data = tmp_path / "data"
    for name in entries:
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_text("x")
    real_copy = data_snapshot.shutil.copy2
    copies = []

    def copy_after_loss(src, dst, **kwargs):
        copies.append(src)
        if len(copies) == 2:
            for backup in (data / "data-backups").iterdir():
                data_snapshot.shutil.rmtree(backup)
        return real_copy(src, dst, **kwargs)

    monkeypatch.setattr(data_snapshot.shutil, "copy2", copy_after_loss)
    with pytest.raises(data_snapshot.SnapshotError, match="disappeared"):
        data_snapshot.snapshot_data_dir_strict(data)
