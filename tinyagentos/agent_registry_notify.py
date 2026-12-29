"""Post-update notifications for agent registry changes (tsk-mqkv4c).

Extracted from ``routes/agent_registry.py`` so the route file does not grow
past its size baseline. Two best-effort notifications fire after a successful
``patch_registry_entry`` update:

* **display_name change** -- a human notification via NotificationStore.
* **handle change** -- an agent-targeted EventBus event (``agent.alias.changed``)
  that lands in ``agent_messages`` so the agent adopts its new alias.

Both are best-effort: the update has already persisted, so a notification
failure must not turn a successful update into a 500.
"""

from __future__ import annotations

import logging

from tinyagentos.events import SystemEvent, emit_event
from tinyagentos.notification_recipient import existing_person_or_admin

logger = logging.getLogger(__name__)


async def notify_after_patch(
    request,
    *,
    canonical_id: str,
    old_name: str,
    new_name: str | None,
    old_handle: str,
    new_handle: str | None,
    record_user_id: str | None,
) -> None:
    """Emit the rename + alias-change notifications after a successful patch.

    Best-effort: neither notification may raise into the request.
    """
    # display_name change -> human notification
    if new_name is not None and new_name != old_name:
        notif_store = getattr(request.app.state, "notifications", None)
        if notif_store is not None:
            try:
                await notif_store.add(
                    title="Agent renamed",
                    message=f"Agent {canonical_id} renamed from {old_name!r} to {new_name!r}",
                    level="info",
                    source="agent_registry",
                    user_id=existing_person_or_admin(
                        record_user_id,
                        getattr(request.app.state, "auth", None),
                    ),
                )
            except Exception:
                logger.warning(
                    "rename notification failed for %s", canonical_id, exc_info=True
                )

    # handle change -> agent-targeted EventBus event. Owner-only delivery
    # (tsk-mqkv4c): the agent's own channel + the owner's stream channel
    # (user:<id>), never the broadcast channel. With no owner on the record the
    # event is private: the agent inbox row is written, but the implicit
    # broadcast fallback is suppressed.
    if new_handle is not None and new_handle != old_handle:
        targets = [canonical_id]
        if record_user_id:
            targets.append(f"user:{record_user_id}")
        try:
            await emit_event(
                request.app.state,
                SystemEvent(
                    kind="agent.alias.changed",
                    source="agent_registry",
                    targets=targets,
                    payload={
                        "canonical_id": canonical_id,
                        "old_handle": old_handle,
                        "new_handle": new_handle,
                    },
                    private=True,
                ),
            )
        except Exception:
            logger.warning(
                "alias-change event emit failed for %s", canonical_id, exc_info=True
            )
