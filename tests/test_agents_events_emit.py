"""Agent registry status / membership changes publish OS events (tsk-g4ad2b #2094).

The emit lives in the state-change layer (AgentRegistryStore), so route-driven
and agent-driven changes both announce. Who receives the frames is covered by
tests/test_agents_events_privacy.py.
"""
import asyncio
import re
from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.events.bus import EventBus

REPO = Path(__file__).resolve().parents[1]
OWNER = "owner-1"


class _Auth:
    def list_users(self):
        return [{"id": "admin-1", "is_admin": True}, {"id": OWNER, "is_admin": False}]


@pytest_asyncio.fixture
async def store(tmp_path):
    s = AgentRegistryStore(tmp_path / "agent_registry.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def bus(store):
    b = EventBus()
    store.set_event_bus(b, _Auth())
    return b


def _drain(q: asyncio.Queue) -> list[str]:
    events = []
    while not q.empty():
        events.append(q.get_nowait())
    assert all(e.payload == {} for e in events)
    return [e.kind for e in events]


@pytest.mark.asyncio
async def test_every_change_reaches_owner_and_admin_never_broadcast(store, bus):
    queues = [await bus.subscribe(c) for c in (f"user:{OWNER}", "user:admin-1")]
    everyone = await bus.subscribe("broadcast")
    row = await store.register(framework="openclaw", display_name="Emit Me", user_id=OWNER)
    await store.set_status(row["canonical_id"], "suspended")
    await store.announce_created(row["canonical_id"])
    await store.delete(row["canonical_id"])
    expected = ["agent.created", "agent.status_changed", "agent.created", "agent.deleted"]
    for q in queues:
        assert _drain(q) == expected
    assert _drain(everyone) == []


@pytest.mark.asyncio
async def test_no_state_change_publishes_nothing(store, bus):
    admin = await bus.subscribe("user:admin-1")
    await store.delete("a-does-not-exist")
    assert await store.revert_activation("a-does-not-exist") is False
    await store.announce_created("a-does-not-exist")
    assert _drain(admin) == []


@pytest.mark.asyncio
async def test_status_change_without_bus_is_silent(store):
    row = await store.register(framework="openclaw", display_name="No Bus")
    updated = await store.set_status(row["canonical_id"], "suspended")
    assert updated["status"] == "suspended"


@pytest.mark.asyncio
async def test_admin_lookup_failure_still_tells_the_owner(store):
    class _Broken:
        def list_users(self):
            raise OSError("unreadable")

    b = EventBus()
    store.set_event_bus(b, _Broken())
    owner = await b.subscribe(f"user:{OWNER}")
    await store.register(framework="openclaw", display_name="Still Told", user_id=OWNER)
    assert _drain(owner) == ["agent.created"]


def test_published_kinds_are_ones_the_agents_app_listens_for():
    source = (REPO / "desktop/src/apps/AgentsApp.tsx").read_text()
    block = re.search(r"const AGENT_EVENT_KINDS = \[(.*?)\]", source, re.S).group(1)
    listened = set(re.findall(r'"([^"]+)"', block))
    assert {"agent.created", "agent.status_changed", "agent.deleted"} <= listened
