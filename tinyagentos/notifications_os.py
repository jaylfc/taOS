"""Rows that come from the notification service of a desktop session (freedesktop).

Kept apart from the store itself; ``NotificationStore`` takes this in as a mixin.
"""
from __future__ import annotations

import json
import time


class OsIdConflict(Exception):
    """An OS notification id was reused with different content (a replay must be identical)."""


class OsNotificationsMixin:
    """``add_os``: idempotent on the id the desktop chose, per person."""

    async def add_os(
        self,
        *,
        user_id: str,
        client_id: str,
        title: str,
        message: str,
        level: str,
        source: str,
        data: dict,
        timestamp: int | None = None,
        replaces: str | None = None,
        digest: str = "",
        quiet: bool = False,
    ) -> tuple[int | None, bool]:
        """Store one OS-originated (freedesktop) notification for ``user_id``.

        Idempotent on ``(user_id, client_id)``: a retry of the same id returns
        the row the first call made and creates nothing (even if the person has
        since read or dismissed it). Ids are per person, so two people can use
        the same id. When ``replaces`` names an earlier client id of the same
        person the row is updated in place (and made unread again) instead of
        a new one being created. Webhooks never see OS rows.

        Raises ``OsIdConflict`` when ``client_id`` was used before with a different
        ``digest`` (the fields that matter); a true retry is byte-equivalent.
        Returns ``(row id, created)``; ``(None, False)`` when the source is muted.

        ``quiet`` stores or updates the row as read and announces nothing.

        The id records live exactly as long as their rows: ``cleanup()`` prunes
        them together. The daemon stamps ``timestamp`` with the time the app raised
        the notification and the route clamps it to the last 30 days, which is the
        retention window, so a retry can only outlive its record after 30 days of
        failed delivery; it then yields one fresh row that ages out again.
        """
        async with self._os_lock:
            async with self._db.execute(
                "SELECT notification_id, digest FROM os_notification_ids WHERE user_id = ? AND client_id = ?",
                (user_id, client_id),
            ) as cur:
                found = await cur.fetchone()
            if found:
                if found[1] != digest:
                    raise OsIdConflict(client_id)
                return found[0], False
            if user_id and await self._is_event_muted(user_id, source):
                return None, False
            if replaces:
                async with self._db.execute(
                    "SELECT notification_id FROM os_notification_ids WHERE user_id = ? AND client_id = ?",
                    (user_id, replaces),
                ) as cur:
                    target = await cur.fetchone()
                if target:
                    ts = int(time.time()) if timestamp is None else int(timestamp)
                    _pref = await self._pref_for(user_id, source)
                    upd = await self._db.execute(
                        "UPDATE notifications SET timestamp = ?, level = ?, title = ?, message = ?, "
                        "source = ?, data = ?, read = ?, archived = 0, show_centre = ? WHERE id = ? AND user_id = ?",
                        (ts, level, title, message, source, json.dumps(data), int(quiet), 1 if _pref["show_centre"] else 0, target[0], user_id),
                    )
                    if upd.rowcount == 0:
                        # The row was removed (retention): the replacement must not be lost.
                        # Store it as a new row and point the old id at it.
                        rid = await self.add(
                            title, message, level=level, source=source, data=data, user_id=user_id,
                            webhook=False, timestamp=timestamp, os_client_id=client_id, os_digest=digest, quiet=quiet,
                        )
                        if rid is not None:
                            await self._db.execute(
                                "UPDATE os_notification_ids SET notification_id = ? WHERE user_id = ? AND client_id = ?",
                                (rid, user_id, replaces),
                            )
                            await self._db.commit()
                        return rid, rid is not None
                    await self._db.execute(
                        "INSERT INTO os_notification_ids (user_id, client_id, notification_id, digest) VALUES (?, ?, ?, ?)",
                        (user_id, client_id, target[0], digest),
                    )
                    await self._db.commit()
                    if quiet:
                        return target[0], False
                    _row = {
                        "id": target[0], "timestamp": ts, "level": level, "title": title,
                        "message": message, "read": False, "source": source, "data": data,
                        "user_id": user_id, "show_centre": _pref["show_centre"],
                    }
                    if _pref["style"] == "alert":
                        _row["persistent"] = True
                    await self._publish(
                        _row,
                        deliver=_pref["style"] != "none"
                        and not (user_id and await self.dnd_active(user_id)),
                    )
                    return target[0], False
            rid = await self.add(
                title, message, level=level, source=source, data=data, user_id=user_id,
                webhook=False, timestamp=timestamp, os_client_id=client_id, os_digest=digest, quiet=quiet,
            )
            return rid, rid is not None
