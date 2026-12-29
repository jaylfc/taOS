"""A cancelled write must not leave its transaction open on the shared connection."""
from __future__ import annotations

import asyncio

import pytest

from tinyagentos.base_store import BaseStore


class _Store(BaseStore):
    SCHEMA = "CREATE TABLE IF NOT EXISTS t (x INTEGER);"


@pytest.mark.asyncio
async def test_a_write_cancelled_during_begin_leaves_the_store_writable(tmp_path):
    store = _Store(tmp_path / "w.db")
    await store.init()
    real, begun = store._db.execute, asyncio.Event()

    async def slow_answer(sql, *args):
        sent = asyncio.ensure_future(real(sql, *args))
        await asyncio.sleep(0)  # the statement is on its way to SQLite
        begun.set()
        await asyncio.sleep(0.2)
        return await sent

    async def work():
        await real("INSERT INTO t VALUES (1)")

    try:
        store._db.execute = slow_answer
        writing = asyncio.create_task(store._immediate_write(work, what="cancelled"))
        await begun.wait()
        writing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await writing
        store._db.execute = real
        await store._immediate_write(work, what="next")
        assert (await (await real("SELECT COUNT(*) FROM t")).fetchone())[0] == 1
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_a_cancelled_begin_never_rolls_back_somebody_elses_write(tmp_path):
    """Some stores also write without the lock: their transaction is not this one's to undo."""
    store = _Store(tmp_path / "s.db")
    await store.init()
    try:
        real = store._db.execute
        theirs = []

        def execute(sql, *args):
            if sql == "BEGIN IMMEDIATE":  # queued just before it, after the store looked
                theirs.append(asyncio.ensure_future(real("INSERT INTO t VALUES (7)")))
            return real(sql, *args)

        store._db.execute = execute

        async def work():
            raise AssertionError("the write was cancelled")

        writing = asyncio.create_task(store._immediate_write(work, what="cancelled"))
        while not theirs:
            await asyncio.sleep(0)
        writing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await writing
        store._db.execute = real
        await theirs[0]
        await store._db.commit()
        assert (await (await real("SELECT COUNT(*) FROM t")).fetchone())[0] == 1
    finally:
        await store.close()
