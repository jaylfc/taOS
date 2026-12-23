"""An install that already has coding_sessions.db gains the live tables."""
from __future__ import annotations

import sqlite3

import pytest

from tinyagentos.coding_sessions.store import CodingSessionStore


@pytest.mark.asyncio
async def test_existing_database_gains_the_live_tables(tmp_path):
    from tinyagentos.coding_live.store import CodingLiveStore

    path = tmp_path / "coding_sessions.db"
    old = CodingSessionStore(path)
    await old.init()
    made = await old.create_session(cli="claude", launch_target="local", workdir="w",
                            repo_source={"kind": "path", "value": "r"}, created_by="u1")
    await old.close()
    db = sqlite3.connect(path)
    before = db.execute("SELECT * FROM coding_sessions").fetchall()
    assert not db.execute("SELECT 1 FROM sqlite_master WHERE name LIKE 'coding_live%'").fetchall()
    db.close()

    for _ in range(2):  # second start: nothing to do, nothing lost
        live = CodingLiveStore(path)
        await live.init()
        cred = await live.create_collector("u1", f"box-{_}")
        assert cred is not None
        await live.close()

    old = CodingSessionStore(path)
    await old.init()
    assert (await old.get_session(made["id"]))["id"] == made["id"]
    await old.close()
    db = sqlite3.connect(path)
    assert db.execute("SELECT * FROM coding_sessions").fetchall() == before
    assert db.execute("SELECT COUNT(*) FROM coding_live_collectors").fetchone()[0] == 2
    db.close()
