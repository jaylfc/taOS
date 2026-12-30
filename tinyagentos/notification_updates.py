"""Counting up a notification that is there already, here and on linked controllers.

A grouped entry ("2 tasks closed in taOS") is one row that changes. ``data["rev"]``
is its version: the desktop shows a higher one as unread again, and a linked
controller takes only a higher one, so a repeated or late delivery never undoes
what the person has read. When "read" for a version arrives before its words, the
copy remembers it (``data["seen"]``) until they come. No live fan-out: counting up makes no new sound.
"""
from __future__ import annotations

import json
import logging
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tinyagentos.notifications import NotificationStore

logger = logging.getLogger(__name__)


def _rev(data) -> int:
    rev = data.get("rev") if isinstance(data, dict) else None
    return rev if isinstance(rev, int) else 0


async def update_in_place(store: NotificationStore, row_id: int, message: str, data: dict) -> bool:
    """Give a row new words and make it unread again; linked controllers get them too.

    False when the person has archived the row or it is gone: write a new one.
    """
    cur = await store._db.execute(
        "UPDATE notifications SET message = ?, data = ?, timestamp = ?, read = 0 WHERE id = ? AND archived = 0",
        (message, json.dumps(data), int(time.time()), row_id),
    )
    await store._db.commit()
    if cur.rowcount == 0:
        return False
    row = await store.get(row_id)
    if row and store._on_mirror_add and not str(row["source"] or "").startswith("mirror:"):
        try:
            await store._on_mirror_add(row)
        except Exception:
            logger.warning("mirror hook failed for %s", row_id, exc_info=True)
    return True


async def take_newer_copy(store: NotificationStore, local_id: int, message: str, data: dict, ts: int) -> None:
    """A row of another controller came again: keep it when it is newer than our copy."""
    copy = await store.get(local_id)
    if copy is None or _rev(data) <= _rev(copy.get("data")):
        return
    seen = copy["data"].get("seen") if isinstance(copy.get("data"), dict) else None
    covered = bool(seen) and _rev(data) <= seen["rev"]
    if seen and _rev(data) < seen["rev"]:
        data = {**data, "seen": seen}
    await store._db.execute(
        "UPDATE notifications SET message = ?, data = ?, timestamp = ?, read = ?, archived = ? WHERE id = ?",
        (message, json.dumps(data), ts, int(covered), int(covered and seen["gone"]), local_id),
    )
    await store._db.commit()


async def state_is_outdated(store: NotificationStore, row_id: int, state: str, rev: int | None) -> bool:
    """Read or dismissed on another controller, but in an older version than ours.

    What the person has not seen must not disappear. ``None`` comes from a
    controller that does not send versions yet: its word counts as before. A
    version we do not have yet is remembered for ``take_newer_copy``.
    """
    if rev is None:
        return False
    async with store._mirror_lock:
        row = await store.get(row_id)
        if row is None:
            return False
        data = row["data"] if isinstance(row.get("data"), dict) else {}
        if rev > _rev(data):
            before = data.get("seen") or {"rev": 0, "gone": False}
            if rev >= before["rev"]:
                gone = state != "read" or (rev == before["rev"] and before["gone"])
                await store._db.execute(
                    "UPDATE notifications SET data = ? WHERE id = ?",
                    (json.dumps({**data, "seen": {"rev": rev, "gone": gone}}), row_id),
                )
                await store._db.commit()
        return _rev(data) > rev
