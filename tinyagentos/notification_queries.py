"""Reads of the notification table that ``NotificationStore.list`` cannot do."""
from __future__ import annotations

import json


async def open_from_source(store, user_id: str, source: str) -> list[dict]:
    """All of *user_id*'s own unarchived rows from *source*, however old:
    ``id`` and ``data`` only."""
    async with store._db.execute(
        "SELECT id, data FROM notifications "
        "WHERE user_id = ? AND source = ? AND archived = 0",
        (user_id, source),
    ) as cur:
        rows = await cur.fetchall()
    return [{"id": r[0], "data": json.loads(r[1]) if r[1] else {}} for r in rows]
