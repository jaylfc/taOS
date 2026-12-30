"""Tests for chat.channels.changed live events."""
from __future__ import annotations

import asyncio
import json
import time
from unittest.mock import MagicMock

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from starlette.datastructures import State

from tinyagentos.events.bus import EventBus, SystemEvent
from tinyagentos.routes.os_events import router as os_events_router
from tinyagentos.chat.channel_store import ChatChannelStore


def _make_app(tmp_path) -> FastAPI:
    import yaml
    from tinyagentos.app import create_app

    cfg = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [
            {"name": "agent1", "host": "localhost", "color": "#fff", "model": "test-model"},
            {"name": "agent2", "host": "localhost", "color": "#fff", "model": "test-model"},
        ],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    (tmp_path / "config.yaml").write_text(yaml.dump(cfg))
    (tmp_path / ".setup_complete").touch()
    app = create_app(data_dir=tmp_path)
    return app


async def _setup_app(tmp_path):
    app = _make_app(tmp_path)
    # Initialize stores that are normally initialized in lifespan
    await app.state.chat_channels.init()
    await app.state.chat_messages.init()
    # event_bus is lifespan-owned; tests that don't run the lifespan must init it.
    from tinyagentos.events.bus import EventBus
    app.state.event_bus = EventBus()
    # Wire event bus to chat_channels store (normally done in lifespan)
    app.state.chat_channels.set_event_bus(app.state.event_bus)
    token = app.state.auth.get_local_token()
    client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )
    return app, client, token


# ---------------------------------------------------------------------------
# EventBus helper for subscribing and collecting events
# ---------------------------------------------------------------------------

async def _collect_events(bus: EventBus, channel: str, kinds: list[str], count: int, timeout: float = 3.0):
    """Collect `count` events of the given kinds from the bus channel."""
    queue = await bus.subscribe(channel)
    collected = []

    async def _collect():
        while len(collected) < count:
            ev = await asyncio.wait_for(queue.get(), timeout=timeout)
            if ev.kind in kinds:
                collected.append(ev)

    try:
        await asyncio.wait_for(_collect(), timeout=timeout)
    except asyncio.TimeoutError:
        pass
    finally:
        await bus.unsubscribe(channel, queue)
    return collected


# ---------------------------------------------------------------------------
# Tests for chat.channels.changed event publishing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_channel_publishes_event_to_members(tmp_path):
    """Creating a channel publishes chat.channels.changed to each human member."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        # Subscribe to user:test-user (the local token owner)
        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        # Create a channel with "user" as a member
        ch = await ch_store.create_channel(
            name="Test Channel",
            type="topic",
            created_by="test-user",
            members=["user", "agent1"],
            description="Test",
            topic="",
        )

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "created"
        assert ev.payload.get("channel_id") == ch["id"]
        # Event should NOT contain channel name or text content
        assert "name" not in ev.payload
        assert "text" not in ev.payload


@pytest.mark.asyncio
async def test_create_channel_publishes_to_agent_member(tmp_path):
    """Creating a channel publishes to agent members too (their user:<agent> channel)."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        collected_agent = []

        async def collect_agent():
            queue = await bus.subscribe("user:agent1")
            while len(collected_agent) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed":
                    collected_agent.append(ev)
            await bus.unsubscribe("user:agent1", queue)

        task = asyncio.create_task(collect_agent())
        await asyncio.sleep(0.1)

        ch = await ch_store.create_channel(
            name="Agent DM",
            type="dm",
            created_by="test-user",
            members=["user", "agent1"],
            description="",
            topic="",
        )

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected_agent) == 1
        ev = collected_agent[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "created"
        assert ev.payload.get("channel_id") == ch["id"]


@pytest.mark.asyncio
async def test_non_member_receives_nothing(tmp_path):
    """A user who is not a member of the channel receives no event."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        collected_other = []

        async def collect_other():
            queue = await bus.subscribe("user:other-user")
            try:
                while True:
                    ev = await asyncio.wait_for(queue.get(), timeout=0.5)
                    if ev.kind == "chat.channels.changed":
                        collected_other.append(ev)
            except asyncio.TimeoutError:
                pass
            await bus.unsubscribe("user:other-user", queue)

        task = asyncio.create_task(collect_other())
        await asyncio.sleep(0.1)

        ch = await ch_store.create_channel(
            name="Private Channel",
            type="topic",
            created_by="test-user",
            members=["user", "agent1"],
            description="",
            topic="",
        )

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected_other) == 0, "Non-member should not receive chat.channels.changed"


@pytest.mark.asyncio
async def test_rename_channel_publishes_event(tmp_path):
    """Renaming a channel publishes chat.channels.changed with action=renamed."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="Original Name",
            type="topic",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "renamed":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        await ch_store.update_channel(ch["id"], name="New Name")

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "renamed"
        assert ev.payload.get("channel_id") == ch["id"]
        assert "name" not in ev.payload  # no content in frame


@pytest.mark.asyncio
async def test_archive_channel_publishes_event(tmp_path):
    """Archiving a channel publishes chat.channels.changed with action=archived."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="To Archive",
            type="topic",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "archived":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        await ch_store.set_settings(ch["id"], {"archived": True})

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "archived"
        assert ev.payload.get("channel_id") == ch["id"]


@pytest.mark.asyncio
async def test_restore_channel_publishes_event(tmp_path):
    """Restoring an archived channel publishes chat.channels.changed with action=restored."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="To Restore",
            type="topic",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )
        await ch_store.set_settings(ch["id"], {"archived": True})

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "restored":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        await ch_store.set_settings(ch["id"], {"archived": False})

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "restored"
        assert ev.payload.get("channel_id") == ch["id"]


@pytest.mark.asyncio
async def test_delete_channel_publishes_event(tmp_path):
    """Deleting a channel publishes chat.channels.changed with action=deleted."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="To Delete",
            type="topic",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "deleted":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        await ch_store.delete_channel(ch["id"])

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "deleted"
        assert ev.payload.get("channel_id") == ch["id"]


@pytest.mark.asyncio
async def test_add_member_publishes_event_to_both(tmp_path):
    """Adding a member publishes chat.channels.changed to old and new members."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="Group",
            type="group",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )

        collected_old = []
        collected_new = []

        async def collect_old():
            queue = await bus.subscribe("user:test-user")
            while len(collected_old) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "member_added":
                    collected_old.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        async def collect_new():
            queue = await bus.subscribe("user:agent2")
            while len(collected_new) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "member_added":
                    collected_new.append(ev)
            await bus.unsubscribe("user:agent2", queue)

        task_old = asyncio.create_task(collect_old())
        task_new = asyncio.create_task(collect_new())
        await asyncio.sleep(0.1)

        await ch_store.add_member(ch["id"], "agent2")

        try:
            await asyncio.wait_for(task_old, timeout=3.0)
            await asyncio.wait_for(task_new, timeout=3.0)
        except asyncio.TimeoutError:
            task_old.cancel()
            task_new.cancel()

        assert len(collected_old) == 1
        assert len(collected_new) == 1
        for ev in [collected_old[0], collected_new[0]]:
            assert ev.kind == "chat.channels.changed"
            assert ev.payload.get("action") == "member_added"
            assert ev.payload.get("channel_id") == ch["id"]
            assert ev.payload.get("member_id") == "agent2"


@pytest.mark.asyncio
async def test_remove_member_publishes_event_to_both(tmp_path):
    """Removing a member publishes chat.channels.changed to remaining and removed member."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="Group",
            type="group",
            created_by="test-user",
            members=["user", "agent1"],
            description="",
            topic="",
        )

        collected_remaining = []
        collected_removed = []

        async def collect_remaining():
            queue = await bus.subscribe("user:test-user")
            while len(collected_remaining) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "member_removed":
                    collected_remaining.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        async def collect_removed():
            queue = await bus.subscribe("user:agent1")
            while len(collected_removed) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "member_removed":
                    collected_removed.append(ev)
            await bus.unsubscribe("user:agent1", queue)

        task_rem = asyncio.create_task(collect_remaining())
        task_remv = asyncio.create_task(collect_removed())
        await asyncio.sleep(0.1)

        await ch_store.remove_member(ch["id"], "agent1")

        try:
            await asyncio.wait_for(task_rem, timeout=3.0)
            await asyncio.wait_for(task_remv, timeout=3.0)
        except asyncio.TimeoutError:
            task_rem.cancel()
            task_remv.cancel()

        assert len(collected_remaining) == 1
        assert len(collected_removed) == 1
        for ev in [collected_remaining[0], collected_removed[0]]:
            assert ev.kind == "chat.channels.changed"
            assert ev.payload.get("action") == "member_removed"
            assert ev.payload.get("channel_id") == ch["id"]
            assert ev.payload.get("member_id") == "agent1"


@pytest.mark.asyncio
async def test_literal_user_member_resolves_to_owner_user_id(tmp_path):
    """The literal 'user' member is resolved to settings.owner_user_id for event delivery."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        # Create a DM channel with literal "user" member (legacy format)
        ch = await ch_store.create_channel(
            name="Legacy DM",
            type="dm",
            created_by="user",
            members=["user", "agent1"],
            description="",
            topic="",
        )
        # Set the owner_user_id to test-user (simulating migration)
        await ch_store.set_settings(ch["id"], {"owner_user_id": "test-user"})

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        # Update the channel (e.g., rename) to trigger event
        await ch_store.update_channel(ch["id"], name="Updated Legacy DM")

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "renamed"
        assert ev.payload.get("channel_id") == ch["id"]


@pytest.mark.asyncio
async def test_failing_bus_does_not_fail_write(tmp_path, monkeypatch):
    """A failing event bus does not fail the channel write operation."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        ch_store: ChatChannelStore = app.state.chat_channels

        # Break the event bus
        original_publish = app.state.event_bus.publish_to

        async def failing_publish(*args, **kwargs):
            raise RuntimeError("Bus is down")

        monkeypatch.setattr(app.state.event_bus, "publish_to", failing_publish)

        # This should not raise despite the bus failing
        ch = await ch_store.create_channel(
            name="Bus Down",
            type="topic",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )

        assert ch is not None
        assert ch["name"] == "Bus Down"

        # Restore
        monkeypatch.setattr(app.state.event_bus, "publish_to", original_publish)


# ---------------------------------------------------------------------------
# HTTP endpoint tests (via routes)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_http_create_channel_publishes_event(tmp_path):
    """POST /api/chat/channels publishes chat.channels.changed."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        resp = await client.post(
            "/api/chat/channels",
            json={
                "name": "HTTP Created",
                "type": "topic",
                "created_by": "test-user",
                "members": ["user", "agent1"],
            },
        )
        assert resp.status_code == 200

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "created"


@pytest.mark.asyncio
async def test_http_update_channel_publishes_event(tmp_path):
    """PUT /api/chat/channels/{id} publishes chat.channels.changed."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="Original",
            type="topic",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "renamed":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        resp = await client.put(
            f"/api/chat/channels/{ch['id']}",
            json={"name": "Updated via HTTP"},
        )
        assert resp.status_code == 200

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "renamed"


@pytest.mark.asyncio
async def test_http_delete_channel_publishes_event(tmp_path):
    """DELETE /api/chat/channels/{id} publishes chat.channels.changed."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="To Delete HTTP",
            type="topic",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "deleted":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        resp = await client.delete(f"/api/chat/channels/{ch['id']}")
        assert resp.status_code == 200

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "deleted"


@pytest.mark.asyncio
async def test_http_add_member_publishes_event(tmp_path):
    """POST /api/chat/channels/{id}/members with action=add publishes event."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="Group",
            type="group",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )

        collected_old = []
        collected_new = []

        async def collect_old():
            queue = await bus.subscribe("user:test-user")
            while len(collected_old) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "member_added":
                    collected_old.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        async def collect_new():
            queue = await bus.subscribe("user:agent2")
            while len(collected_new) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "member_added":
                    collected_new.append(ev)
            await bus.unsubscribe("user:agent2", queue)

        task_old = asyncio.create_task(collect_old())
        task_new = asyncio.create_task(collect_new())
        await asyncio.sleep(0.1)

        resp = await client.post(
            f"/api/chat/channels/{ch['id']}/members",
            json={"action": "add", "slug": "agent2"},
        )
        assert resp.status_code == 200

        try:
            await asyncio.wait_for(task_old, timeout=3.0)
            await asyncio.wait_for(task_new, timeout=3.0)
        except asyncio.TimeoutError:
            task_old.cancel()
            task_new.cancel()

        assert len(collected_old) == 1
        assert len(collected_new) == 1
        for ev in [collected_old[0], collected_new[0]]:
            assert ev.kind == "chat.channels.changed"
            assert ev.payload.get("action") == "member_added"
            assert ev.payload.get("member_id") == "agent2"


@pytest.mark.asyncio
async def test_http_remove_member_publishes_event(tmp_path):
    """POST /api/chat/channels/{id}/members with action=remove publishes event."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="Group",
            type="group",
            created_by="test-user",
            members=["user", "agent1"],
            description="",
            topic="",
        )

        collected_remaining = []
        collected_removed = []

        async def collect_remaining():
            queue = await bus.subscribe("user:test-user")
            while len(collected_remaining) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "member_removed":
                    collected_remaining.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        async def collect_removed():
            queue = await bus.subscribe("user:agent1")
            while len(collected_removed) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "member_removed":
                    collected_removed.append(ev)
            await bus.unsubscribe("user:agent1", queue)

        task_rem = asyncio.create_task(collect_remaining())
        task_remv = asyncio.create_task(collect_removed())
        await asyncio.sleep(0.1)

        resp = await client.post(
            f"/api/chat/channels/{ch['id']}/members",
            json={"action": "remove", "slug": "agent1"},
        )
        assert resp.status_code == 200

        try:
            await asyncio.wait_for(task_rem, timeout=3.0)
            await asyncio.wait_for(task_remv, timeout=3.0)
        except asyncio.TimeoutError:
            task_rem.cancel()
            task_remv.cancel()

        assert len(collected_remaining) == 1
        assert len(collected_removed) == 1
        for ev in [collected_remaining[0], collected_removed[0]]:
            assert ev.kind == "chat.channels.changed"
            assert ev.payload.get("action") == "member_removed"
            assert ev.payload.get("member_id") == "agent1"


@pytest.mark.asyncio
async def test_http_archive_channel_publishes_event(tmp_path):
    """PATCH /api/chat/channels/{id} with archived=true publishes event."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="To Archive HTTP",
            type="topic",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "archived":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        resp = await client.patch(
            f"/api/chat/channels/{ch['id']}",
            json={"archived": True},
        )
        assert resp.status_code == 200

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "archived"


@pytest.mark.asyncio
async def test_http_restore_channel_publishes_event(tmp_path):
    """PATCH /api/chat/channels/{id} with archived=false publishes event."""
    app, client, _token = await _setup_app(tmp_path)
    async with client:
        bus: EventBus = app.state.event_bus
        ch_store: ChatChannelStore = app.state.chat_channels

        ch = await ch_store.create_channel(
            name="To Restore HTTP",
            type="topic",
            created_by="test-user",
            members=["user"],
            description="",
            topic="",
        )
        await ch_store.set_settings(ch["id"], {"archived": True})

        collected = []

        async def collect():
            queue = await bus.subscribe("user:test-user")
            while len(collected) < 1:
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev.kind == "chat.channels.changed" and ev.payload.get("action") == "restored":
                    collected.append(ev)
            await bus.unsubscribe("user:test-user", queue)

        task = asyncio.create_task(collect())
        await asyncio.sleep(0.1)

        resp = await client.patch(
            f"/api/chat/channels/{ch['id']}",
            json={"archived": False},
        )
        assert resp.status_code == 200

        try:
            await asyncio.wait_for(task, timeout=3.0)
        except asyncio.TimeoutError:
            task.cancel()

        assert len(collected) == 1
        ev = collected[0]
        assert ev.kind == "chat.channels.changed"
        assert ev.payload.get("action") == "restored"
