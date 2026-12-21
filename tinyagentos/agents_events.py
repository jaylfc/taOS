"""OS-event emits for agent registry status / membership changes (tsk-g4ad2b).

The emit lives in the state-change layer (``AgentRegistryStore``), not in the
route handlers, so route-driven and agent-driven changes both announce
(jaylfc/taOS#2094, parity law).

Privacy: an agent is visible to its owner and to admins only, and registry
reads hide it from everyone else. So a frame is published to those people's
``user:<id>`` channels, never to ``broadcast``, and carries an EMPTY payload:
it only says "refetch", and the client reads the change through the
permission-checked routes. The same holds for the bus replay buffer.
"""
from __future__ import annotations

import logging
from typing import Optional

from tinyagentos.events.bus import EventBus, SystemEvent

logger = logging.getLogger(__name__)

# The kinds published here; the desktop Agents app subscribes to them
# (AGENT_EVENT_KINDS in desktop/src/apps/AgentsApp.tsx).
STATUS_CHANGED_KIND = "agent.status_changed"
CREATED_KIND = "agent.created"
DELETED_KIND = "agent.deleted"


class AgentEventBusMixin:
    """Bus seam and publisher for :class:`AgentRegistryStore`."""

    _event_bus: Optional[EventBus] = None
    _event_auth = None

    def set_event_bus(self, event_bus: Optional[EventBus], auth=None) -> None:
        """Late-bind the bus. *auth* (an ``AuthManager``) names the admins;
        without it only the agent's owner is told."""
        self._event_bus = event_bus
        self._event_auth = auth

    async def announce_created(self, canonical_id: str) -> None:
        """Announce *canonical_id* again once something the clients list from
        (the deploy's config entry) has caught up with the registry row."""
        record = await self.get(canonical_id)
        if record is not None:
            await self._announce(CREATED_KIND, record.get("user_id"))

    async def _announce(self, kind: str, owner_id: Optional[str]) -> None:
        """Tell the owner and every admin that the agent list changed.

        Called after the commit and best effort: a dropped event must never
        break the write that already landed.
        """
        if self._event_bus is None:
            return
        recipients = {owner_id} if owner_id else set()
        try:
            if self._event_auth is not None:
                recipients.update(
                    u["id"] for u in self._event_auth.list_users() if u["is_admin"]
                )
        except Exception:  # noqa: BLE001 - the owner is still told
            logger.exception("agents_events: could not list admins for %s", kind)
        for user_id in recipients:
            channel = f"user:{user_id}"
            try:
                await self._event_bus.publish_to(
                    channel,
                    SystemEvent(
                        kind=kind, source="agent_registry", targets=[channel], payload={}
                    ),
                )
            except Exception:  # noqa: BLE001 - a dropped event must not break the write
                logger.exception("agents_events: publish failed for %s", kind)
