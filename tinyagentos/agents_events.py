"""OS-event emits for agent registry status / membership changes (tsk-g4ad2b).

jaylfc/taOS#2094 follow-up (lead msg 10352): every path that changes an agent's
registry status or membership must publish an OS event, including agent-driven
ones (parity law). The emit therefore lives in the STATE-CHANGE layer
(``AgentRegistryStore``), not in the route handlers, so no caller can bypass it
by calling the store directly.

The emit logic lives HERE, in a new module, not in ``agent_registry_store.py``:
that file sits exactly at its file-size baseline (1879), and the repo's ratchet
is a strict ``>`` with no trailer for baselined growth. The store keeps only a
thin ``set_event_bus`` seam plus one-line ``await _publish_agents_event(...)``
calls at its commit points; all of the event construction lives in this module.

Event shape mirrors ``projects.task.changed`` (tsk-yh36f7): the frame carries
the entity kind + id + the changed scalar, never the entity payload, published
to the ``broadcast`` channel so ``GET /api/os/events`` delivers it to every
subscribed client. The Agents app subscribes to these kinds and re-fetches
(see desktop/src/apps/AgentsApp.tsx).
"""
from __future__ import annotations

import logging
from typing import Optional

from tinyagentos.events.bus import EventBus, SystemEvent

logger = logging.getLogger(__name__)

# The OS-event kinds this module publishes. The desktop Agents app subscribes to
# exactly these (desktop/src/apps/AgentsApp.tsx AGENT_EVENT_KINDS); keep the two
# lists in sync. ``agent.status_changed`` covers every lifecycle transition
# (approve/reject/suspend/reactivate/revoke); ``agent.created`` covers a
# membership addition (the client kind is ``agent.created``, not
# ``agent.registered``). ``agent.deleted`` covers a membership removal. The
# client also lists ``agent.archived`` / ``agent.restored``, but those are
# container-level lifecycle events served by routes/agents.py, not the registry
# store, so this module does not emit them yet (see docs/agent-coordination.md).
STATUS_CHANGED_KIND = "agent.status_changed"
CREATED_KIND = "agent.created"
DELETED_KIND = "agent.deleted"


async def publish_agent_status_changed(
    event_bus: Optional[EventBus],
    canonical_id: str,
    status: str,
    actor: str = "",
) -> None:
    """Announce a registry status transition on the OS event bus.

    No-op when *event_bus* is None (the store runs bus-less in tests and in any
    deployment that has not wired the bus). A publish failure is logged and
    swallowed: the status write has already committed, so a dropped event must
    never roll back or break the transition that landed.
    """
    if event_bus is None:
        return
    try:
        await event_bus.broadcast(
            SystemEvent(
                kind=STATUS_CHANGED_KIND,
                source="agent_registry",
                targets=["broadcast"],
                payload={
                    "canonical_id": canonical_id,
                    "status": status,
                    "actor": actor,
                },
            )
        )
    except Exception:  # noqa: BLE001 - a dropped event must not break the write
        logger.exception(
            "agents_events: status publish failed for %s -> %s", canonical_id, status
        )


async def publish_agent_created(
    event_bus: Optional[EventBus],
    canonical_id: str,
    status: str,
    framework: str = "",
) -> None:
    """Announce a new registry membership on the OS event bus (kind ``agent.created``).

    Same no-op / swallow contract as :func:`publish_agent_status_changed`.
    """
    if event_bus is None:
        return
    try:
        await event_bus.broadcast(
            SystemEvent(
                kind=CREATED_KIND,
                source="agent_registry",
                targets=["broadcast"],
                payload={
                    "canonical_id": canonical_id,
                    "status": status,
                    "framework": framework,
                },
            )
        )
    except Exception:  # noqa: BLE001 - a dropped event must not break the write
        logger.exception("agents_events: create publish failed for %s", canonical_id)


async def publish_agent_deleted(
    event_bus: Optional[EventBus],
    canonical_id: str,
) -> None:
    """Announce a registry membership removal on the OS event bus (kind ``agent.deleted``).

    Same no-op / swallow contract as :func:`publish_agent_status_changed`.
    """
    if event_bus is None:
        return
    try:
        await event_bus.broadcast(
            SystemEvent(
                kind=DELETED_KIND,
                source="agent_registry",
                targets=["broadcast"],
                payload={
                    "canonical_id": canonical_id,
                },
            )
        )
    except Exception:  # noqa: BLE001 - a dropped event must not break the write
        logger.exception("agents_events: delete publish failed for %s", canonical_id)


async def announce_agent_deleted(
    event_bus: Optional[EventBus],
    canonical_id: str,
    rowcount: int,
) -> None:
    """Announce a membership removal, but ONLY when the DELETE removed a row.

    A repeated cleanup or an unknown id must not emit a removal event for no
    state change (CodeRabbit, agent_registry_store.py:1124). The rowcount gate
    lives HERE, not in the store, so the baselined ``agent_registry_store.py``
    keeps a one-line call site and stays at its file-size baseline (tsk-g4ad2b
    follow-up, lead msg 10652: net zero for the store).
    """
    if rowcount <= 0:
        return
    await publish_agent_deleted(event_bus, canonical_id)


class AgentEventBusMixin:
    """Bus seam for :class:`AgentRegistryStore`, kept HERE (not in the store).

    The store sits exactly at its file-size baseline (1879) and the repo's
    ratchet is a strict ``>`` with no trailer for baselined growth, so the
    ``_event_bus`` attribute and the ``set_event_bus`` seam live in this mixin
    instead of the store. The store inherits it and calls the two ``publish_*``
    helpers above from its commit points; app.py late-binds the bus through
    ``set_event_bus`` (the same seam the task store uses).
    """

    _event_bus: Optional[EventBus] = None

    def set_event_bus(self, event_bus: Optional[EventBus]) -> None:
        self._event_bus = event_bus