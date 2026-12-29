"""Tests for the agent handle-change notification (tsk-mqkv4c).

Covers:
  - PATCH handle emits an agent-targeted EventBus event (agent_messages).
  - PATCH with the same handle is a no-op (no event emitted).
  - PATCH handle failure does not turn a successful update into a 500.
"""

import json

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks


@pytest_asyncio.fixture
async def client(app, tmp_data_dir):
    """Async client with agent_registry + agent_messages initialised, authenticated as admin."""
    from tinyagentos.events import EventBus, SystemEventStore

    registry_store = app.state.agent_registry
    if registry_store._db is None:
        await registry_store.init()

    msg_store = app.state.agent_messages
    if msg_store._db is not None:
        await msg_store.close()
    await msg_store.init()

    # The lifespan wires these; the bare ``app`` fixture does not run it, so
    # wire the event sinks the alias-change emit needs.
    app.state.event_bus = EventBus()
    system_events = SystemEventStore(tmp_data_dir / "system-events.db")
    await system_events.init()
    app.state.system_events = system_events

    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    uid = record["id"] if record else ""
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    app.state._startup_complete = True

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    ) as c:
        yield c

    await registry_store.close()
    await msg_store.close()
    await system_events.close()


@pytest.mark.asyncio
async def test_handle_change_emits_agent_notification(client, app):
    """Changing an agent's handle emits an agent-targeted notification via EventBus."""
    reg = await client.post(
        "/api/agents/registry/register",
        json={"framework": "openclaw", "display_name": "Test Agent", "handle": "@old"},
    )
    assert reg.status_code == 200, reg.text
    canonical_id = reg.json()["canonical_id"]

    patch = await client.patch(
        f"/api/agents/registry/{canonical_id}",
        json={"handle": "@new"},
    )
    assert patch.status_code == 200, patch.text
    assert patch.json()["handle"] == "@new"

    # Check that the agent received a notification via agent_messages
    msg_store = app.state.agent_messages
    messages = await msg_store.get_messages(canonical_id, limit=10)
    alias_events = [
        m for m in messages
        if m["to"] == canonical_id and "agent.alias.changed" in m["message"]
    ]
    assert len(alias_events) > 0, f"expected agent.alias.changed event, got: {messages}"

    # Verify the payload contains the handle change
    event_msg = json.loads(alias_events[0]["message"])
    assert event_msg["kind"] == "agent.alias.changed"
    assert event_msg["payload"]["old_handle"] == "@old"
    assert event_msg["payload"]["new_handle"] == "@new"


@pytest.mark.asyncio
async def test_handle_same_value_is_noop(client, app):
    """PATCH with the same handle does not emit a notification."""
    reg = await client.post(
        "/api/agents/registry/register",
        json={"framework": "openclaw", "display_name": "Same Handle", "handle": "@same"},
    )
    assert reg.status_code == 200, reg.text
    canonical_id = reg.json()["canonical_id"]

    patch = await client.patch(
        f"/api/agents/registry/{canonical_id}",
        json={"handle": "@same"},
    )
    assert patch.status_code == 200, patch.text
    assert patch.json()["handle"] == "@same"

    msg_store = app.state.agent_messages
    messages = await msg_store.get_messages(canonical_id, limit=10)
    alias_events = [
        m for m in messages
        if m["to"] == canonical_id and "agent.alias.changed" in m["message"]
    ]
    assert len(alias_events) == 0, f"expected no alias-change event, got: {alias_events}"


@pytest.mark.asyncio
async def test_handle_change_failure_does_not_break_update(client, app, monkeypatch):
    """A failed handle-change event emission does not turn a successful update into a 500."""
    reg = await client.post(
        "/api/agents/registry/register",
        json={"framework": "openclaw", "display_name": "Test Agent", "handle": "@old"},
    )
    assert reg.status_code == 200, reg.text
    canonical_id = reg.json()["canonical_id"]

    # Monkeypatch emit_event where it is CALLED (the helper module's namespace),
    # so the fault path in notify_after_patch is exercised.
    async def raise_emit(*args, **kwargs):
        raise RuntimeError("event bus unavailable")

    monkeypatch.setattr("tinyagentos.agent_registry_notify.emit_event", raise_emit)

    patch = await client.patch(
        f"/api/agents/registry/{canonical_id}",
        json={"handle": "@new"},
    )
    # The update should still succeed (200), not fail with 500
    assert patch.status_code == 200, patch.text
    assert patch.json()["handle"] == "@new"
