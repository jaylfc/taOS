"""A slow session list must not hold the agent events, and removing an account
stays repeatable when the clean-up of its sessions fails."""
from __future__ import annotations

import asyncio

import pytest

from .conftest import full, row
from .test_live_device import Stream, fast  # noqa: F401  (fixture)


@pytest.mark.asyncio
async def test_agent_events_go_on_while_the_session_list_hangs(live, clock, fast, monkeypatch):
    device = await live.device(live.admin_id)
    asked = asyncio.Event()

    async def hang(user_id):
        asked.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(live.app.state.coding_live_store, "list_sessions", hang)
    stream = Stream(live, device)
    try:
        await asyncio.wait_for(asked.wait(), timeout=5)
        live.app.state.config.agents = [
            {"name": "late-one", "framework": "openclaw", "user_id": live.admin_id}]
        await stream.settle()
        # revoking ends the agent events, and with them the whole stream
        assert "late-one" in await stream.end()
    finally:
        stream.task.cancel()


@pytest.mark.asyncio
async def test_a_failed_clean_up_leaves_the_account_to_delete_again(live, clock, monkeypatch):
    bob_id, bob = live.person("bob")
    async with bob:
        made = await live.collector(bob)
    await live.sync(made["credential"], full(row()))
    store = live.app.state.coding_live_store
    real = store.remove_user

    async def fail(user_id):
        monkeypatch.setattr(store, "remove_user", real)
        raise RuntimeError("database is locked")

    monkeypatch.setattr(store, "remove_user", fail)
    with pytest.raises(RuntimeError):
        await live.admin.delete("/auth/users/bob")
    assert live.app.state.auth.find_user("bob") is not None
    r = await live.admin.delete("/auth/users/bob")
    assert r.status_code == 200, r.text
    assert await store.list_sessions(bob_id) == []
    assert await store.by_credential(made["credential"]) is None


@pytest.mark.asyncio
async def test_a_refused_deletion_touches_no_sessions(live, clock):
    made = await live.collector(live.admin)
    await live.sync(made["credential"], full(row()))
    r = await live.admin.delete("/auth/users/admin")
    assert r.status_code == 400, r.text
    store = live.app.state.coding_live_store
    assert len(await store.list_sessions(live.admin_id)) == 1
    assert await store.by_credential(made["credential"]) is not None
