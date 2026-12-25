# tinyagentos/device_push_audience.py
"""Which registered devices a user-less notification row may reach (tsk-ar5prv).

``send_device_push`` in ``tinyagentos/notifications_push.py`` fans one
notification row out to registered phones.  A row WITHOUT a ``user_id`` is a
broadcast (a machine went offline, a system notice), and the file that owns that
fan-out sits exactly at its size ratchet ceiling, so the audience choice for a
broadcast lives here instead: one function, no SQL, no sending.

The rule (card tsk-ar5prv):

- Every registered device that is not revoked and not blocked may receive the
  row -- ``device_store.list_deliverable()`` is the one source of that list.
- ``delivery_check`` is an optional async callable ``(user_id) -> bool``.  It is
  consulted ONCE per person, so a person with two phones is asked once and both
  get the row together; each person keeps their own mute / style / Do Not
  Disturb settings.
- A check that RAISES counts as "no" for that person and the others are still
  sent: one broken preference read must not silence everyone.
- A device row with no ``user_id`` is never checked and never sent.

Personal rows (a ``user_id`` on the row) never come through here: they are
decided where they are inserted and ``send_device_push`` lists their devices
directly.
"""
from __future__ import annotations

import logging
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)


async def broadcast_devices(
    device_store,
    delivery_check: Callable[[str], Awaitable[bool]] | None,
) -> list[dict]:
    """The devices a user-less row may reach, in store order.

    Returns every deliverable device when ``delivery_check`` is None (the
    caller decides whether that means "send" or "not send"), and only the
    devices whose person answered True when a check is given.  A check that
    raises counts as False for that person; the rest are unaffected.
    """
    devices = await device_store.list_deliverable()
    if delivery_check is None or not devices:
        return devices

    allowed: dict[str, bool] = {}
    kept: list[dict] = []
    for device in devices:
        user_id = device.get("user_id") or ""
        if user_id not in allowed:
            try:
                allowed[user_id] = bool(await delivery_check(user_id))
            except Exception:  # noqa: BLE001 - a failing check is "no" for this person
                logger.warning("notif-push: device delivery check failed", exc_info=True)
                allowed[user_id] = False
        if allowed[user_id]:
            kept.append(device)
    return kept