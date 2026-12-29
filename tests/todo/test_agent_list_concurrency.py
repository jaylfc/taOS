"""Two writers and a reader on one agent list store at the same time (tsk-gs5qe4).

Each test holds one call at a named point with an event, so the order of the
two calls is fixed and does not depend on the speed of the machine.
"""

from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from tinyagentos.todo.agent_list_store import AgentListStore


@pytest_asyncio.fixture
async def store(tmp_path):
    s = AgentListStore(tmp_path / "todo.db")
    await s.init()
    yield s
    await s.close()


def _entry(text: str) -> tuple:
    return (text, "", "u1", None, None, None)


def _pause_history(store, monkeypatch, *, on_call: int, fail: bool):
    """Hold the write open at its *on_call*-th history row, then go on or fail."""
    reached, go_on, calls, real = asyncio.Event(), asyncio.Event(), [], store._write_history

    async def _held(**kw):
        calls.append(1)
        await real(**kw)
        if len(calls) == on_call:
            reached.set()
            await go_on.wait()
            if fail:
                raise RuntimeError("the second half of the write fails")

    monkeypatch.setattr(store, "_write_history", _held)
    return reached, go_on


async def _reads_during_the_write(store, item_id: str, reached, go_on):
    """Start every public read while the write is open, then let the write go on."""
    await asyncio.wait_for(reached.wait(), 10)
    reads = [asyncio.ensure_future(c) for c in (
        store.list_items(agent_id="agent-a"), store.get_item(item_id),
        store.current_version(item_id), store.history_for_item(item_id),
    )]
    await asyncio.wait(reads, timeout=0.3)
    go_on.set()
    return await asyncio.wait_for(asyncio.gather(*reads), 10)


@pytest.mark.asyncio
async def test_reads_never_show_a_write_that_is_undone(store, monkeypatch):
    first = await store.add_item(agent_id="agent-a", text="first", added_by="u1")
    second = await store.add_item(agent_id="agent-a", text="second", added_by="u1")
    reached, go_on = _pause_history(store, monkeypatch, on_call=2, fail=True)
    write = asyncio.ensure_future(store.reorder_items(
        [(first["id"], 8, "u1", 1), (second["id"], 9, "u1", 1)], agent_id="agent-a"
    ))
    items, item, version, history = await _reads_during_the_write(
        store, first["id"], reached, go_on
    )
    with pytest.raises(RuntimeError):
        await write
    assert items == [first, second]
    assert (item, version, len(history)) == (first, 1, 1)


@pytest.mark.asyncio
async def test_reads_show_a_write_that_is_kept_in_full(store, monkeypatch):
    """The control: the same reads beside a write that succeeds."""
    first = await store.add_item(agent_id="agent-a", text="first", added_by="u1")
    second = await store.add_item(agent_id="agent-a", text="second", added_by="u1")
    reached, go_on = _pause_history(store, monkeypatch, on_call=2, fail=False)
    write = asyncio.ensure_future(store.reorder_items(
        [(first["id"], 8, "u1", 1), (second["id"], 9, "u1", 1)], agent_id="agent-a"
    ))
    items, item, version, history = await _reads_during_the_write(
        store, first["id"], reached, go_on
    )
    moved = await write
    assert items == moved
    assert (item, version, len(history)) == (moved[0], 2, 2)


def _second_writer_after_commit(store, monkeypatch, second):
    """Run *second* (another writer) right after the first write is committed."""
    real, answers = store._immediate_write, []

    async def _write(work, *, what, **kw):
        result = await real(work, what=what, **kw)
        if not answers:
            answers.append(None)
            answers[0] = await asyncio.create_task(second())
        return result

    monkeypatch.setattr(store, "_immediate_write", _write)
    return answers


@pytest.mark.asyncio
async def test_change_answers_with_its_own_version(store, monkeypatch):
    item = await store.add_item(agent_id="agent-a", text="start", added_by="u1")
    answers = _second_writer_after_commit(store, monkeypatch, lambda: store.change_item(
        item["id"], text="from B", by="b", base_version=2
    ))
    a = await store.change_item(item["id"], text="from A", by="a", base_version=1)
    assert (a["text"], a["version"]) == ("from A", 2)
    assert (answers[0]["text"], answers[0]["version"]) == ("from B", 3)
    assert (await store.get_item(item["id"]))["version"] == 3


@pytest.mark.asyncio
async def test_add_answers_with_the_items_as_added(store, monkeypatch):
    async def _second():
        (item,) = await store.list_items(agent_id="agent-a")
        return await store.change_item(item["id"], text="from B", by="b", base_version=1)

    answers = _second_writer_after_commit(store, monkeypatch, _second)
    created = await store.add_items([_entry("from A")], agent_id="agent-a")
    assert [(i["text"], i["version"]) for i in created] == [("from A", 1)]
    assert (answers[0]["text"], answers[0]["version"]) == ("from B", 2)


@pytest.mark.asyncio
async def test_reorder_answers_with_its_own_position(store, monkeypatch):
    item = await store.add_item(agent_id="agent-a", text="x", added_by="u1")
    answers = _second_writer_after_commit(store, monkeypatch, lambda: store.reorder_items(
        [(item["id"], 7, "b", 2)], agent_id="agent-a"
    ))
    moved = await store.reorder_items([(item["id"], 5, "a", 1)], agent_id="agent-a")
    assert [(i["position"], i["version"]) for i in moved] == [(5, 2)]
    assert [(i["position"], i["version"]) for i in answers[0]] == [(7, 3)]
