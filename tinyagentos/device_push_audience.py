# tinyagentos/device_push_audience.py
"""Which registered devices a user-less notification row may reach (tsk-ar5prv).

``send_device_push`` in ``tinyagentos/notifications_push.py`` fans one
notification row out to registered phones.  A row WITHOUT a ``user_id`` is a
broadcast (a machine went offline, a system notice), and the file that owns that
fan-out sits exactly at its size ratchet ceiling, so the audience choice for a
broadcast lives here instead: one function, no SQL, no sending.

The rule (card tsk-ar5prv):

- Only a row that is meant for everyone goes out: ``is_for_everyone`` names the
  sources (machines, backends, taOS itself).  Some rows without a ``user_id``
  are about ONE person's agent or permission and only miss their recipient;
  those stay off every phone, as before, until they name the person.
- Every registered device that is not revoked and not blocked may receive the
  row -- ``device_store.list_deliverable()`` is the one source of that list. It
  is read again after the checks, so a device that was blocked or removed while
  they ran gets nothing.
- ``delivery_check`` is an async callable ``(user_id) -> bool``.  It is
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


_EVERYONE_PREFIXES = ("worker.", "backend.")
_EVERYONE_SOURCES = frozenset({"system.update", "system.maintenance", "system.memory", "model.promoted"})


def is_for_everyone(source: str | None) -> bool:
    """Whether a user-less row of this source is a notice for every person."""
    source = source or ""
    return source in _EVERYONE_SOURCES or source.startswith(_EVERYONE_PREFIXES)


def broadcast_check(auth, notif_store, source: str) -> Callable[[str], Awaitable[bool]]:
    """The per-person check for a user-less row: the account still exists and
    the person's own settings allow the source.

    An old install with one password has no accounts and an empty person id, so
    an empty id is judged by the settings alone.  A lookup that fails counts as
    "no": ``send_web_push`` keeps a person whose check raises, so raising here
    would send the row to an account nobody could confirm.
    """
    async def check(user_id: str) -> bool:
        try:
            if user_id and auth.get_user_by_id(user_id) is None:
                return False
        except Exception:  # noqa: BLE001 - an unreadable account list proves nobody
            logger.warning("notif-push: account lookup failed", exc_info=True)
            return False
        return await notif_store.live_delivery_allowed(user_id, source)

    return check


async def broadcast_devices(
    device_store,
    delivery_check: Callable[[str], Awaitable[bool]],
    source: str | None,
) -> list[dict]:
    """The devices a user-less row of ``source`` may reach, in store order.

    Only the devices whose person answered True.  A check that raises counts
    as False for that person; the rest are unaffected.
    """
    if not is_for_everyone(source):
        return []
    allowed: dict[str, bool] = {}
    for device in await device_store.list_deliverable():
        user_id = device.get("user_id")
        if not user_id or user_id in allowed:
            continue
        try:
            allowed[user_id] = bool(await delivery_check(user_id))
        except Exception:  # noqa: BLE001 - a failing check is "no" for this person
            logger.warning("notif-push: device delivery check failed", exc_info=True)
            allowed[user_id] = False
    if not any(allowed.values()):
        return []
    return [d for d in await device_store.list_deliverable() if allowed.get(d.get("user_id"))]


async def get_fresh_device(device_store, device_id: str) -> dict | None:
    """Re-read a device from the store once immediately before sending.

    Returns the fresh device row, or None when the device is gone, blocked,
    or has no push token any more.  The caller should treat None as
    \"skip this device\".
    """
    if device_store is None:
        return None
    fresh = await device_store.get(device_id)
    if fresh is None:
        return None
    if fresh.get("blocked") or not fresh.get("push_token"):
        return None
    return fresh
