"""The dispatcher's lease must not take a card that waits to be checked."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tinyagentos.projects.dispatcher import DispatcherService
from tinyagentos.projects.dispatcher_store import DispatcherConfig

from .conftest import register_agent_with_grant, seed_board_with_cards


@pytest.mark.asyncio
async def test_the_lease_does_not_take_a_waiting_card(real_stores, tmp_path):
    board, tasks = await seed_board_with_cards(real_stores, "u1", "Test Board", 1)
    tid = tasks[0]["id"]
    cid = await register_agent_with_grant(real_stores, "agent-a", board["id"], "project_tasks")
    store = real_stores.task_store
    assert await store.claim_task(tid, cid)
    assert await store.mark_to_check(tid, cid) is None
    await real_stores.dispatcher_store.insert_lease(
        user_id="u1", task_id=tid, project_id=board["id"], canonical_id=cid,
        assignee_written=cid, reason="test", assigned_at=1000.0, lease_expires_at=1900.0,
    )
    service = DispatcherService(SimpleNamespace(
        config=SimpleNamespace(agents=[], wake_budget={"global_default": 100}),
        data_dir=tmp_path, project_store=real_stores.project_store,
        project_task_store=store, dispatcher_store=real_stores.dispatcher_store,
        agent_registry=real_stores.registry, agent_grants=real_stores.grants,
        chat_channels=None, chat_messages=None,
    ))
    counts = await service.reconcile_user("u1", DispatcherConfig(user_id="u1"), now=10**12)
    assert counts["expired"] == 0
    task = await store.get_task(tid)
    assert (task["status"], task["claimed_by"]) == ("claimed", cid)
    assert task["to_check_at"] > 0
