from __future__ import annotations

import logging
from typing import Any

from tinyagentos.events.bus import SystemEvent
from tinyagentos.notification_labels import admin_user_ids

logger = logging.getLogger(__name__)


def _admin_recipients(app_state: Any) -> list[str]:
    return admin_user_ids(app_state)


async def publish_live_change(
    app_state: Any,
    *,
    kind: str,
    user_ids: list[str] | None = None,
    include_admins: bool = False,
    payload: dict[str, Any] | None = None,
) -> None:
    """Publish a content-free live-change event to specific user channels.

    Events carry only kind/id over the wire (SSE strips payload details for the
    client, and we keep payload minimal). Never broadcast private changes.
    Publish failure is logged and never fails the caller's write.

    This helper is the single publish path used by stores/routes so web, CLI and
    agent writes emit the same event.
    """
    bus = getattr(app_state, "event_bus", None)
    if bus is None:
        return

    recipients: list[str] = []
    if include_admins:
        recipients.extend(_admin_recipients(app_state))
    if user_ids:
        recipients.extend([u for u in user_ids if u])
    # dedupe, preserve order
    seen: set[str] = set()
    uniq: list[str] = []
    for uid in recipients:
        if uid and uid not in seen:
            seen.add(uid)
            uniq.append(uid)
    if not uniq:
        return

    safe_payload = {"id": payload.get("id")} if payload and "id" in payload else {}
    # Preserve non-sensitive scope hints that UIs may need for targeted refresh.
    if payload:
        for key in ("agent", "namespace", "item_id"):
            if key in payload:
                safe_payload[key] = payload[key]

    for uid in uniq:
        try:
            await bus.publish_to(
                f"user:{uid}",
                SystemEvent(
                    kind=kind,
                    source="live",
                    targets=[f"user:{uid}"],
                    payload=safe_payload,
                ),
            )
        except Exception:
            logger.warning("live change publish failed kind=%s user=%s", kind, uid, exc_info=True)
