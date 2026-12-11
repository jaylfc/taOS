"""RED-first tests for the agent status/membership event emits (tsk-g4ad2b #2094).

The lead's follow-up (msg 10352): every path that changes an agent's registry
status or membership must publish an OS event, including agent-driven ones
(parity law). The emit lives in the state-change layer (AgentRegistryStore),
not in the route handlers, so no caller can bypass it. The emit logic itself
lives in a new tinyagentos/agents_events.py helper (the bus seam is the
AgentEventBusMixin there; agent_registry_store.py grows by only the import +
class-declaration change + the emit call sites).

These tests fail on the unmodified branch because AgentRegistryStore has no
event-bus seam and publishes nothing.
"""
import pytest
import pytest_asyncio

from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.events.bus import EventBus

# The exact kinds the desktop Agents app subscribes to (AgentsApp.tsx
# AGENT_EVENT_KINDS). The server-side emits must match these so a subscriber
# filtered to the client's list actually receives them.
AGENT_EVENT_KINDS = [
    "agent.status_changed",
    "agent.created",
    "agent.deleted",
    "agent.archived",
    "agent.restored",
]


@pytest_asyncio.fixture
async def store(tmp_path):
    s = AgentRegistryStore(tmp_path / "agent_registry.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def bus(store):
    """A real EventBus late-bound to the store (the app-factory wiring shape)."""
    b = EventBus()
    store.set_event_bus(b)
    return b


class TestStatusChangePublishes:
    @pytest.mark.asyncio
    async def test_status_change_through_store_publishes_event(self, store, bus):
        """A status change through the store publishes an agent.status_changed event."""
        import asyncio

        row = await store.register(framework="openclaw", display_name="Emit Me")
        canonical_id = row["canonical_id"]

        # register() published agent.created, which the bus replay buffer
        # re-delivers to a late subscriber. Subscribe, drain the replayed
        # membership frame, THEN trigger the status transition so the next frame
        # is the one under test.
        q = await bus.subscribe("broadcast")
        while not q.empty():
            q.get_nowait()
        await store.set_status(canonical_id, "suspended")
        event = await asyncio.wait_for(q.get(), timeout=2.0)

        assert event.kind == "agent.status_changed"
        assert event.payload.get("canonical_id") == canonical_id
        assert event.payload.get("status") == "suspended"

    @pytest.mark.asyncio
    async def test_status_change_without_bus_is_silent(self, store):
        """With no bus bound, a status change still works (no crash, no publish)."""
        row = await store.register(framework="openclaw", display_name="No Bus")
        updated = await store.set_status(row["canonical_id"], "suspended")
        assert updated["status"] == "suspended"

    @pytest.mark.asyncio
    async def test_register_publishes_agent_created(self, store, bus):
        """register() through the store publishes agent.created (the client kind)."""
        import asyncio

        q = await bus.subscribe("broadcast")
        row = await store.register(framework="openclaw", display_name="New Member")
        event = await asyncio.wait_for(q.get(), timeout=2.0)
        assert event.kind == "agent.created"
        assert event.payload.get("canonical_id") == row["canonical_id"]

    @pytest.mark.asyncio
    async def test_delete_publishes_agent_deleted(self, store, bus):
        """delete() through the store publishes agent.deleted (membership removal)."""
        import asyncio

        row = await store.register(framework="openclaw", display_name="Doomed")
        canonical_id = row["canonical_id"]
        q = await bus.subscribe("broadcast")
        while not q.empty():
            q.get_nowait()
        await store.delete(canonical_id)
        event = await asyncio.wait_for(q.get(), timeout=2.0)
        assert event.kind == "agent.deleted"
        assert event.payload.get("canonical_id") == canonical_id


class TestEndToEndSubscriberReceivesClientKinds:
    @pytest.mark.asyncio
    async def test_store_register_reaches_subscriber_filtered_to_agent_event_kinds(
        self, store, bus
    ):
        """End-to-end: store.register() -> bus -> a subscriber filtered to the
        client's AGENT_EVENT_KINDS receives the agent.created frame.

        This is the lead's msg 10368 mismatch test: the server kind must be the
        SAME string the desktop Agents app subscribes to, or a newly registered
        agent would never refresh the list. The subscriber here mirrors the
        client's kinds filter exactly.
        """
        import asyncio

        # A subscriber that only accepts the client's AGENT_EVENT_KINDS (the
        # AgentsApp.tsx filter), exactly as useOsEvents(kinds, ...) does.
        q = await bus.subscribe("broadcast")
        received = []

        def deliver(event):
            if event.kind in AGENT_EVENT_KINDS:
                received.append(event)

        row = await store.register(framework="openclaw", display_name="End To End")
        canonical_id = row["canonical_id"]

        # The register frame was already broadcast; drain the replay buffer and
        # run it through the client kinds filter.
        while not q.empty():
            deliver(q.get_nowait())

        assert any(
            e.kind == "agent.created" and e.payload.get("canonical_id") == canonical_id
            for e in received
        ), f"no agent.created frame reached the AGENT_EVENT_KINDS subscriber; got {[e.kind for e in received]}"
