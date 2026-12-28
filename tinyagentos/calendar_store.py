"""Multi-user SQLite store for calendars and events.

Nothing is ever removed: a delete marks the row and can be undone. Every change
runs in one write transaction and raises ``version`` by one. Readers take the
same lock, so they never see a change that is not committed.

Events are in :mod:`tinyagentos.calendar_events_store`.
"""
from __future__ import annotations

import time
import uuid
from typing import TYPE_CHECKING

from tinyagentos.base_store import BaseStore
from tinyagentos.calendar_events_store import PARENT_LIVE, CalendarEventsMixin
from tinyagentos.calendar_schema import CALENDAR_COLUMNS, SCHEMA, calendar_from_row, upgrade
from tinyagentos.calendar_series_store import CalendarSeriesMixin
from tinyagentos.events.bus import SystemEvent

if TYPE_CHECKING:
    from tinyagentos.events.bus import EventBus


class CalendarNotEmpty(Exception):
    """The calendar still has events."""


class VersionConflict(Exception):
    """The caller's version is not the stored one; ``current`` is what is stored."""

    def __init__(self, current: dict):
        super().__init__("version conflict")
        self.current = current


class PreconditionFailed(Exception):
    """If-Match named an etag that is not the stored one."""


def check_unchanged(record: dict, version: int | None, if_match: tuple[str, ...] | None) -> None:
    """Refuse a write made from an older copy than the stored one."""
    if if_match is not None and "*" not in if_match and record.get("etag") not in if_match:
        raise PreconditionFailed("the event changed since it was read")
    if version is not None and version != record["version"]:
        raise VersionConflict(record)


class CalendarStore(CalendarEventsMixin, CalendarSeriesMixin, BaseStore):
    SCHEMA = SCHEMA

    def __init__(self, db_path, *, event_bus: "EventBus | None" = None):
        super().__init__(db_path)
        self._event_bus = event_bus

    def set_event_bus(self, event_bus: "EventBus") -> None:
        self._event_bus = event_bus

    async def _post_init(self) -> None:
        await upgrade(self._db)

    # ------------------------------- calendars -------------------------------

    async def list_calendars(self, user_id: str, *, include_deleted: bool = False) -> list[dict]:
        live = "" if include_deleted else " AND deleted = 0"
        async with self._tx_lock:
            cursor = await self._db.execute(
                f"SELECT {CALENDAR_COLUMNS} FROM calendars WHERE user_id = ?{live} "
                "ORDER BY is_default DESC, name ASC, id",
                (user_id,),
            )
            rows = await cursor.fetchall()
        return [calendar_from_row(r) for r in rows]

    async def get_calendar(self, calendar_id: str, user_id: str) -> dict | None:
        async with self._tx_lock:
            return await self._live_calendar(calendar_id, user_id)

    async def _live_calendar(self, calendar_id: str, user_id: str) -> dict | None:
        """For use inside a transaction or under the lock."""
        row = await self._row("calendars", CALENDAR_COLUMNS, calendar_id, user_id)
        cal = calendar_from_row(row) if row else None
        return None if cal is None or cal["deleted"] else cal

    async def create_calendar(
        self,
        *,
        user_id: str,
        name: str,
        color: str = "#3b82f6",
        description: str = "",
        is_default: bool = False,
    ) -> dict:
        calendar_id = f"cal-{uuid.uuid4().hex[:12]}"
        now = int(time.time())

        async def work() -> dict:
            if is_default:
                await self._clear_default(user_id)
            await self._db.execute(
                "INSERT INTO calendars (id, user_id, name, color, description, is_default, "
                "created_at, updated_at, change_seq) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)",
                (calendar_id, user_id, name, color, description, int(is_default), now, now),
            )
            return await self._live_calendar(calendar_id, user_id)

        cal = await self._immediate_write(work, what="calendar create")
        await self._emit("calendar.event_created", "calendars", user_id, calendar_id)
        return cal

    async def _clear_default(self, user_id: str) -> None:
        await self._db.execute(
            "UPDATE calendars SET is_default = 0, version = version + 1, "
            "change_seq = change_seq + 1, updated_at = ? "
            "WHERE user_id = ? AND is_default = 1",
            (int(time.time()), user_id),
        )

    async def update_calendar(
        self,
        calendar_id: str,
        user_id: str,
        *,
        version: int | None = None,
        name: str | None = None,
        color: str | None = None,
        description: str | None = None,
        is_default: bool | None = None,
    ) -> dict | None:
        fields = {"name": name, "color": color, "description": description}
        fields = {k: v for k, v in fields.items() if v is not None}

        async def change(cal: dict, _row) -> dict:
            if is_default and not cal["is_default"]:
                await self._clear_default(user_id)
            if is_default is not None and is_default != cal["is_default"]:
                return {**fields, "is_default": int(is_default)}
            return fields

        return await self._change_calendar(calendar_id, user_id, version, change, "calendar.event_updated")

    async def delete_calendar(
        self, calendar_id: str, user_id: str, *, version: int | None = None
    ) -> dict | None:
        """Mark an empty calendar deleted. Raises CalendarNotEmpty while it has live events."""

        async def change(_cal: dict, _row) -> dict:
            # A changed occurrence of a deleted series is not a live event.
            cursor = await self._db.execute(
                "SELECT 1 FROM events WHERE calendar_id = ? AND user_id = ? AND deleted = 0 "
                f"AND {PARENT_LIVE} LIMIT 1",
                (calendar_id, user_id),
            )
            if await cursor.fetchone():
                raise CalendarNotEmpty("the calendar still has events")
            return {"deleted": 1, "deleted_at": time.time(), "is_default": 0}

        return await self._change_calendar(calendar_id, user_id, version, change, "calendar.event_deleted")

    async def restore_calendar(
        self, calendar_id: str, user_id: str, *, version: int | None = None
    ) -> dict | None:
        async def change(cal: dict, _row) -> dict:
            return {"deleted": 0, "deleted_at": None} if cal["deleted"] else {}

        return await self._change_calendar(
            calendar_id, user_id, version, change, "calendar.event_updated", restoring=True
        )

    async def _change_calendar(self, calendar_id, user_id, version, change, kind, *, restoring=False):
        return await self._change_row(
            "calendars", CALENDAR_COLUMNS, calendar_from_row, calendar_id, user_id,
            version=version, change=change, kind=kind, restoring=restoring,
        )

    # --------------------------------- shared ---------------------------------

    async def _row(self, table: str, columns: str, row_id: str, user_id: str):
        cursor = await self._db.execute(
            f"SELECT {columns} FROM {table} WHERE id = ? AND user_id = ?", (row_id, user_id)
        )
        return await cursor.fetchone()

    async def _bump(self, calendar_id: str, user_id: str) -> int:
        """Raise the calendar's change_seq. Only inside the transaction of the write it counts."""
        await self._db.execute(
            "UPDATE calendars SET change_seq = change_seq + 1 WHERE id = ? AND user_id = ?",
            (calendar_id, user_id),
        )
        row = await (await self._db.execute(
            "SELECT change_seq FROM calendars WHERE id = ? AND user_id = ?", (calendar_id, user_id)
        )).fetchone()
        return row[0]

    async def _write_fields(self, table: str, row_id: str, user_id: str, fields: dict) -> None:
        # Column names come from this package, never from a request.
        names = ", ".join(f"{c} = ?" for c in fields)
        await self._db.execute(
            f"UPDATE {table} SET {names}, version = version + 1, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            (*fields.values(), int(time.time()), row_id, user_id),
        )

    async def _change_row(
        self, table, columns, from_row, row_id, user_id, *, version, change, kind, restoring=False,
        if_match: tuple[str, ...] | None = None,
    ) -> dict | None:
        """Read a row, check the version, let *change* name the new columns, write them.

        All in one transaction. None when the person has no such row (a deleted
        one counts only when *restoring*).
        """

        async def work() -> tuple[dict | None, bool]:
            row = await self._row(table, columns, row_id, user_id)
            if row is None:
                return None, False
            record = from_row(row)
            if record["deleted"] and not restoring:
                return None, False
            check_unchanged(record, version, if_match)
            fields = await change(record, row)
            if not fields:
                return record, False
            if table == "events":
                await self._write_event(record, user_id, fields)
            else:
                await self._write_fields(table, row_id, user_id, fields)
                await self._bump(row_id, user_id)
            return from_row(await self._row(table, columns, row_id, user_id)), True

        record, changed = await self._immediate_write(work, what=f"{table} change")
        if changed:
            await self._emit(kind, table, user_id, row_id)
        return record

    async def _emit(self, kind: str, entity_type: str, user_id: str, row_id: str) -> None:
        """Say what changed, never what it contains. Agents are not sent these at all."""
        if self._event_bus is None:
            return
        channel = f"user:{user_id}"
        await self._event_bus.publish_to(
            channel,
            SystemEvent(
                kind=kind,
                source="calendar",
                targets=[channel],
                payload={"entity_type": entity_type, "id": row_id},
            ),
        )
