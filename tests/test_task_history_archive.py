"""Archive-mirror + write-transaction tests for task history (tsk-jn37rt).

Verbatim move out of ``test_task_history.py`` to keep that module under the
file-size baseline. These tests exercise the store directly (``_store`` helper,
duplicated below) -- the archive mirror must be a post-commit effect, and the
before-values read must run inside the write transaction.
"""
from __future__ import annotations

import pytest

from tinyagentos.projects.task_store import ProjectTaskStore


async def _store(tmp_path, **kw):
    s = ProjectTaskStore(tmp_path / "projects.db", **kw)
    await s.init()
    return s


async def _events(s, task_id):
    """All task_events rows for *task_id*, newest first (test helper)."""
    async with s._read(
        "SELECT * FROM task_events WHERE task_id = ? ORDER BY ts DESC, id DESC",
        (task_id,),
    ) as cur:
        rows = await cur.fetchall()
        keys = [d[0] for d in cur.description]
    return [dict(zip(keys, r)) for r in rows]


class _RecordingArchive:
    """Stand-in for the taOSmd archive writer; records every mirror call."""

    def __init__(self):
        self.calls: list = []

    async def record(self, **kwargs):
        self.calls.append(kwargs)


@pytest.mark.asyncio
async def test_rolled_back_event_is_not_mirrored_to_archive(tmp_path):
    """A mutation whose transaction rolls back must NOT reach the archive.

    The mirror used to fire through ``loop.create_task`` at event-record time,
    so an event whose transaction was still rolled back afterwards was already
    mirrored: the archive told a history that never happened. The mirror must
    be a post-commit effect instead (dropped with the transaction).

    The rollback is driven by making ``commit()`` itself fail: ``tx()`` catches
    any exception, rolls back, and drops its queued effects -- so a mirror that
    was scheduled eagerly (before the commit) is observable as a stray record,
    while a queued post-commit effect is discarded.
    """
    import asyncio
    import sqlite3

    s = await _store(tmp_path)
    assert s._db is not None
    t = await s.create_task("prj-1", "T", "alice")  # no archive bound yet

    archive = _RecordingArchive()
    s.set_memory_archive(archive)

    real_commit = s._db.commit

    async def _fail_commit(*a, **kw):
        raise sqlite3.OperationalError("commit boom")

    s._db.commit = _fail_commit
    try:
        with pytest.raises(sqlite3.OperationalError):
            await s.update_task(t["id"], title="T2")
    finally:
        s._db.commit = real_commit

    # Give any already-scheduled mirror task every chance to run.
    await asyncio.sleep(0.05)
    assert archive.calls == [], (
        "a rolled-back event was mirrored to the archive: "
        f"{[c.get('summary') for c in archive.calls]}"
    )
    await s.close()


@pytest.mark.asyncio
async def test_committed_event_mirrors_with_element_id(tmp_path):
    """A committed event mirrors once, carrying the element it belongs to.

    The mirror payload omitted ``element_id`` entirely (resolved for the event
    row, never passed on), so the archive copy could not be filtered by
    element the way the history endpoint can.
    """
    import asyncio

    archive = _RecordingArchive()
    s = await _store(tmp_path)
    s.set_memory_archive(archive)
    await s.create_task("prj-1", "T", "alice", element_id="el-7")
    # Sleep lets a detached mirror task (the pre-fix behaviour) run before the
    # assertion, so the RED reason is the missing element_id and not an
    # un-flushed task.  Post-fix the mirror is awaited by the commit flush and
    # has already run.
    await asyncio.sleep(0.05)
    created = [c for c in archive.calls if c["event_type"] == "task_event"]
    assert len(created) == 1, [c.get("summary") for c in archive.calls]
    assert "element_id" in created[0]["data"], (
        f"mirror payload lacks element_id: {sorted(created[0]['data'])}"
    )
    assert created[0]["data"]["element_id"] == "el-7"
    await s.close()


@pytest.mark.asyncio
async def test_update_before_read_runs_inside_its_write_transaction(tmp_path):
    """The before-values read must run under the same transaction as the UPDATE.

    Read outside the transaction, a concurrent writer between the read and the
    UPDATE makes every event's ``before`` pair wrong: the history then describes
    a transition nobody made. The read and the UPDATE must be one atomic scope.

    The discriminator is the pre-read's distinctive column list (priority and
    the rest of the editable columns): the event-context read inside
    ``_record_event`` selects only ``title, element_id`` and must not be
    mistaken for it, so the test fails when the pre-read sits before the
    BEGIN and passes only when it runs inside the transaction.
    """
    log: list = []
    s = await _store(tmp_path)
    assert s._db is not None
    t = await s.create_task("prj-1", "T", "alice")

    real_execute = s._db.execute
    real_commit = s._db.commit

    def _recorded(sql, *a, **kw):
        log.append(" ".join(sql.split()))
        return real_execute(sql, *a, **kw)

    async def _logged_commit(*a, **kw):
        log.append("COMMIT")
        return await real_commit(*a, **kw)

    s._db.execute = _recorded
    s._db.commit = _logged_commit
    try:
        await s.update_task(t["id"], title="T2")
    finally:
        s._db.execute = real_execute
        s._db.commit = real_commit

    begin = max(i for i, x in enumerate(log) if x.upper().startswith("BEGIN"))
    commit = next(i for i, x in enumerate(log[begin:], begin) if x.upper().startswith("COMMIT"))
    # The before-read's signature: the full editable-column list, which the
    # event-context read (title, element_id only) never selects.
    before_reads = [
        i for i, x in enumerate(log)
        if x.upper().startswith("SELECT") and "priority" in x and "FROM project_tasks" in x
    ]
    assert before_reads, f"no before-read logged at all: {log}"
    for i in before_reads:
        assert i > begin, (
            f"before-read at {log[i]!r} runs BEFORE the write transaction "
            f"(BEGIN@{begin}): a concurrent writer between the read and the "
            "UPDATE corrupts the event's before pair"
        )
        assert i < commit, f"before-read at {log[i]!r} runs after the COMMIT@{commit}"
    await s.close()


def test_update_before_read_is_lexically_inside_the_transaction_block():
    """Source-structure guard for the same invariant (ast, not indentation).

    The comment above the read claimed it ran INSIDE the transaction while the
    read itself sat outside the ``async with self._tx():`` block. This pins the
    lexically nested position so the claim cannot drift from the code again.

    Round-4 split: the before-read moved to ``TaskHistoryMixin.
    _read_history_before_values`` (projects/task_history_record.py) so the
    store module stays under the file-size baseline. The read still runs
    inside update_task's ``self._tx()`` block -- the helper is awaited within
    it -- so this guard now pins the HELPER CALL's nested position, which is
    the same invariant expressed at the split boundary.
    """
    import ast
    from pathlib import Path

    src = Path("tinyagentos/projects/task_store.py").read_text()
    tree = ast.parse(src)
    fn = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "update_task"
    )
    tx_blocks = [
        node for node in ast.walk(fn)
        if isinstance(node, ast.AsyncWith)
        and any(
            isinstance(item.context_expr, ast.Call)
            and isinstance(item.context_expr.func, ast.Attribute)
            and item.context_expr.func.attr == "_tx"
            for item in node.items
        )
    ]
    assert tx_blocks, "update_task has no self._tx() block"
    # The before-read is a call to the history mixin helper (round-4 split);
    # pin that the CALL sits lexically inside the _tx() block.
    reads = [
        node for node in ast.walk(fn)
        if isinstance(node, ast.Await)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Attribute)
        and node.value.func.attr == "_read_history_before_values"
    ]
    assert reads, "update_task has no _read_history_before_values call"
    for read in reads:
        assert any(
            read.lineno >= tx.lineno
            and (read.end_lineno or read.lineno) <= (tx.end_lineno or tx.lineno)
            for tx in tx_blocks
        ), (
            "the before-read is not lexically inside the self._tx() block "
            "(read-then-write gap: a concurrent writer between them corrupts "
            "the event's before pair)"
        )


@pytest.mark.asyncio
async def test_record_event_returns_the_inserted_eid(tmp_path):
    """Blocker 1 (tsk-jn37rt r4): _record_event must RETURN the event id it
    inserted, so revert_event can use it directly instead of a follow-up
    ``_read_last_event_id`` query.

    The follow-up read was a race: a concurrent writer inserting a newer event
    between the revert's tx-commit and the read would make revert return the
    WRONG id. Returning the eid from the INSERT removes the query entirely.
    """
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "Original", "alice", body="v1")
    await s.update_task(t["id"], title="Changed", body="v2")
    title_ev = next(e for e in await _events(s, t["id"]) if e["field"] == "title")
    # revert_event must return a result whose id is the NEW revert event's id,
    # and that id must match the row actually stored (not a re-read of the
    # newest event by timestamp).
    result = await s.revert_event(t["id"], title_ev["id"], "bob")
    rev = [e for e in await _events(s, t["id"]) if e["action"] == "task.reverted"]
    assert len(rev) == 1
    assert result["id"] == rev[0]["id"]
    await s.close()
