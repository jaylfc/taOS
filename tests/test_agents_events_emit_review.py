"""RED-first tests for the PR #4822 CodeRabbit follow-ups (tsk-g4ad2b).

Three verified-still-valid findings, each pinned here so it FAILS on the
unmodified head (224a6628c) and PASSes after the fix:

- ``test_delete_of_unknown_id_does_not_publish``: ``delete()`` must emit
  ``agent.deleted`` only when the DELETE actually removed a row (CodeRabbit:
  agent_registry_store.py:1124). An unknown/repeated delete currently emits a
  removal event for no state change.
- ``test_status_change_forwards_actor``: ``set_status(actor=...)`` must forward
  the actor to the published event (CodeRabbit: agent_registry_store.py:1554).
  The route supplies ``actor=user.user_id`` but the emit call drops it.
- ``test_fragment_names_agent_created_event``: the changelog fragment must name
  the registration event ``agent.created`` (what the publisher emits), not
  ``agent.registered`` (CodeRabbit:
  changelog.d/tsk-g4ad2b-server-emits-followup.md:3).
"""
import asyncio
from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.events.bus import EventBus

REPO = Path(__file__).resolve().parents[1]
FRAGMENT = REPO / "changelog.d" / "tsk-g4ad2b-server-emits-followup.md"


@pytest_asyncio.fixture
async def store(tmp_path):
    s = AgentRegistryStore(tmp_path / "agent_registry.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def bus(store):
    b = EventBus()
    store.set_event_bus(b)
    return b


@pytest.mark.asyncio
async def test_delete_of_unknown_id_does_not_publish(store, bus):
    """delete() of an id that is not in the registry must NOT emit agent.deleted.

    Before the fix, delete() emitted unconditionally, so a repeated cleanup or an
    unknown id produced a removal event for no state change (CodeRabbit :1124).
    """
    q = await bus.subscribe("broadcast")
    while not q.empty():
        q.get_nowait()
    # Delete an id that was never registered.
    await store.delete("a-does-not-exist")
    # Give any (incorrect) publish a chance to land.
    try:
        event = await asyncio.wait_for(q.get(), timeout=0.5)
    except asyncio.TimeoutError:
        event = None
    assert event is None, (
        f"deleting an unknown id must not publish agent.deleted; got {event!r}"
    )
    # And a real delete still publishes.
    row = await store.register(framework="openclaw", display_name="Doomed")
    while not q.empty():
        q.get_nowait()
    await store.delete(row["canonical_id"])
    event = await asyncio.wait_for(q.get(), timeout=2.0)
    assert event.kind == "agent.deleted"
    assert event.payload.get("canonical_id") == row["canonical_id"]


@pytest.mark.asyncio
async def test_status_change_forwards_actor(store, bus):
    """set_status(actor=...) must forward the actor into the event payload.

    The admin route passes actor=user.user_id (routes/agent_registry.py:1040) but
    the store's publish call dropped it, so the event carried actor="" (CodeRabbit
    :1554).
    """
    row = await store.register(framework="openclaw", display_name="Attributed")
    canonical_id = row["canonical_id"]
    q = await bus.subscribe("broadcast")
    while not q.empty():
        q.get_nowait()
    await store.set_status(canonical_id, "suspended", actor="user-42")
    event = await asyncio.wait_for(q.get(), timeout=2.0)
    assert event.kind == "agent.status_changed"
    assert event.payload.get("actor") == "user-42", (
        f"the transition actor must be forwarded to the event; got "
        f"{event.payload.get('actor')!r}"
    )


def test_fragment_names_agent_created_event():
    """The changelog fragment must name the registration event agent.created.

    The publisher emits CREATED_KIND = "agent.created" (agents_events.py), but the
    fragment said agent.registered, so a subscriber following the fragment would
    filter on a kind that is never emitted (CodeRabbit fragment:3).
    """
    text = FRAGMENT.read_text()
    assert "agent.registered" not in text, (
        "the fragment still names agent.registered; the publisher emits "
        "agent.created"
    )
    assert "agent.created" in text, (
        "the fragment must name agent.created, the kind the publisher emits"
    )