from __future__ import annotations

import json
import time
import uuid
from typing import TYPE_CHECKING

from tinyagentos.base_store import BaseStore
from tinyagentos.events.bus import SystemEvent

if TYPE_CHECKING:
    from tinyagentos.events.bus import EventBus

CALENDAR_SCHEMA = """
CREATE TABLE IF NOT EXISTS calendars (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#3b82f6',
    description TEXT NOT NULL DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_calendars_user ON calendars(user_id);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    calendar_id TEXT NOT NULL,
    user_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    start_ts REAL NOT NULL,
    end_ts REAL NOT NULL,
    all_day INTEGER NOT NULL DEFAULT 0,
    location TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    attendees_json TEXT NOT NULL DEFAULT '[]',
    deleted INTEGER NOT NULL DEFAULT 0,
    deleted_at REAL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_calendar ON events(calendar_id);
CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id);
CREATE INDEX IF NOT EXISTS idx_events_range ON events(user_id, start_ts, end_ts);
CREATE INDEX IF NOT EXISTS idx_events_deleted ON events(deleted);
"""


def _row_to_calendar(row) -> dict:
    return {
        "id": row[0],
        "user_id": row[1],
        "name": row[2],
        "color": row[3],
        "description": row[4],
        "is_default": bool(row[5]),
        "created_at": row[6],
        "updated_at": row[7],
    }


def _row_to_event(row) -> dict:
    return {
        "id": row[0],
        "calendar_id": row[1],
        "user_id": row[2],
        "title": row[3],
        "start": row[4],
        "end": row[5],
        "all_day": bool(row[6]),
        "location": row[7],
        "notes": row[8],
        "attendees": json.loads(row[9]) if row[9] else [],
        "deleted": bool(row[10]),
        "deleted_at": row[11],
        "created_at": row[12],
        "updated_at": row[13],
    }


_CAL_COLUMNS = (
    "id, user_id, name, color, description, is_default, created_at, updated_at"
)

_EVT_COLUMNS = (
    "id, calendar_id, user_id, title, start_ts, end_ts, all_day, "
    "location, notes, attendees_json, deleted, deleted_at, created_at, updated_at"
)


class CalendarNotEmpty(Exception):
    """The calendar still has events."""


class CalendarGone(Exception):
    """The calendar of a deleted event no longer exists."""


class CalendarStore(BaseStore):
    """Multi-user SQLite store for calendars and events."""

    SCHEMA = CALENDAR_SCHEMA

    def __init__(self, db_path, *, event_bus: "EventBus | None" = None):
        super().__init__(db_path)
        self._event_bus = event_bus

    def set_event_bus(self, event_bus: "EventBus") -> None:
        self._event_bus = event_bus

    # ------------------------------- calendars -------------------------------

    async def list_calendars(self, user_id: str) -> list[dict]:
        async with self._db.execute(
            f"SELECT {_CAL_COLUMNS} FROM calendars WHERE user_id = ? ORDER BY is_default DESC, name ASC",
            (user_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [_row_to_calendar(r) for r in rows]

    async def get_calendar(self, calendar_id: str, user_id: str) -> dict | None:
        async with self._db.execute(
            f"SELECT {_CAL_COLUMNS} FROM calendars WHERE id = ? AND user_id = ?",
            (calendar_id, user_id),
        ) as cursor:
            row = await cursor.fetchone()
        return _row_to_calendar(row) if row else None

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
                f"INSERT INTO calendars ({_CAL_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (calendar_id, user_id, name, color, description, 1 if is_default else 0, now, now),
            )
            return await self.get_calendar(calendar_id, user_id)

        cal = await self._immediate_write(work, what="calendar create")
        await self._emit("calendar.event_created", "calendars", user_id, calendar_id)
        return cal

    async def _clear_default(self, user_id: str) -> None:
        await self._db.execute("UPDATE calendars SET is_default = 0 WHERE user_id = ?", (user_id,))

    async def update_calendar(
        self,
        calendar_id: str,
        user_id: str,
        *,
        name: str | None = None,
        color: str | None = None,
        description: str | None = None,
        is_default: bool | None = None,
    ) -> dict | None:
        fields = {"name": name, "color": color, "description": description}
        if is_default is not None:
            fields["is_default"] = 1 if is_default else 0
        fields = {k: v for k, v in fields.items() if v is not None}
        if not fields:
            return await self.get_calendar(calendar_id, user_id)

        async def work() -> dict | None:
            if await self.get_calendar(calendar_id, user_id) is None:
                return None
            if is_default:
                await self._clear_default(user_id)
            await self._set("calendars", calendar_id, user_id, fields)
            return await self.get_calendar(calendar_id, user_id)

        cal = await self._immediate_write(work, what="calendar update")
        if cal:
            await self._emit("calendar.event_updated", "calendars", user_id, calendar_id)
        return cal

    async def _set(self, table: str, row_id: str, user_id: str, fields: dict) -> None:
        """Write *fields* (column names from this file, never from a request) to one row."""
        cols = ", ".join(f"{c} = ?" for c in fields)
        await self._db.execute(
            f"UPDATE {table} SET {cols}, updated_at = ? WHERE id = ? AND user_id = ?",
            (*fields.values(), int(time.time()), row_id, user_id),
        )

    async def delete_calendar(self, calendar_id: str, user_id: str) -> bool:
        """Delete an empty calendar. Raises CalendarNotEmpty while it still has events."""

        async def work() -> bool:
            async with self._db.execute(
                "SELECT 1 FROM events WHERE calendar_id = ? AND user_id = ? AND deleted = 0 LIMIT 1",
                (calendar_id, user_id),
            ) as cursor:
                if await cursor.fetchone():
                    raise CalendarNotEmpty("the calendar still has events")
            cursor = await self._db.execute(
                "DELETE FROM calendars WHERE id = ? AND user_id = ?", (calendar_id, user_id)
            )
            return cursor.rowcount > 0

        deleted = await self._immediate_write(work, what="calendar delete")
        if deleted:
            await self._emit("calendar.event_deleted", "calendars", user_id, calendar_id)
        return deleted

    # ----------------------------------- events -----------------------------------

    async def list_events(
        self,
        user_id: str,
        *,
        start: float | None = None,
        end: float | None = None,
        calendar_id: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict]:
        where = ["user_id = ?"]
        params = [user_id]
        if not include_deleted:
            where.append("deleted = 0")
        if start is not None:
            where.append("end_ts >= ?")
            params.append(start)
        if end is not None:
            where.append("start_ts <= ?")
            params.append(end)
        if calendar_id is not None:
            where.append("calendar_id = ?")
            params.append(calendar_id)
        sql = f"SELECT {_EVT_COLUMNS} FROM events WHERE {' AND '.join(where)} ORDER BY start_ts ASC"
        async with self._db.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
        return [_row_to_event(r) for r in rows]

    async def get_event(self, event_id: str, user_id: str, include_deleted: bool = False) -> dict | None:
        where = "id = ? AND user_id = ?"
        params = [event_id, user_id]
        if not include_deleted:
            where += " AND deleted = 0"
        async with self._db.execute(
            f"SELECT {_EVT_COLUMNS} FROM events WHERE {where}", params
        ) as cursor:
            row = await cursor.fetchone()
        return _row_to_event(row) if row else None

    async def create_event(
        self,
        *,
        user_id: str,
        calendar_id: str,
        title: str,
        start: float,
        end: float,
        all_day: bool = False,
        location: str = "",
        notes: str = "",
        attendees: list[dict] | None = None,
    ) -> dict:
        event_id = f"evt-{uuid.uuid4().hex[:12]}"
        now = int(time.time())

        async def work() -> dict:
            if await self.get_calendar(calendar_id, user_id) is None:
                raise ValueError("calendar not found")
            await self._db.execute(
                f"INSERT INTO events ({_EVT_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)",
                (event_id, calendar_id, user_id, title, start, end, 1 if all_day else 0,
                 location, notes, json.dumps(attendees or []), now, now),
            )
            return await self.get_event(event_id, user_id)

        evt = await self._immediate_write(work, what="calendar event create")
        await self._emit("calendar.event_created", "events", user_id, event_id)
        return evt

    async def update_event(
        self,
        event_id: str,
        user_id: str,
        *,
        title: str | None = None,
        start: float | None = None,
        end: float | None = None,
        all_day: bool | None = None,
        location: str | None = None,
        notes: str | None = None,
        attendees: list[dict] | None = None,
    ) -> dict | None:
        """Change an event. Raises ValueError when it would start after it ends."""
        fields = {"title": title, "start_ts": start, "end_ts": end, "location": location, "notes": notes}
        if all_day is not None:
            fields["all_day"] = 1 if all_day else 0
        if attendees is not None:
            fields["attendees_json"] = json.dumps(attendees)
        fields = {k: v for k, v in fields.items() if v is not None}
        if not fields:
            return await self.get_event(event_id, user_id)

        def change(evt: dict) -> dict:
            if fields.get("start_ts", evt["start"]) > fields.get("end_ts", evt["end"]):
                raise ValueError("start must be before or equal to end")
            return fields

        return await self._change_event(event_id, user_id, change)

    async def _change_event(self, event_id: str, user_id: str, change) -> dict | None:
        """Read an event, let *change* work out the new columns from it, and write them, as one step."""

        async def work() -> dict | None:
            evt = await self.get_event(event_id, user_id)
            if evt is None:
                return None
            await self._set("events", event_id, user_id, change(evt))
            return await self.get_event(event_id, user_id)

        evt = await self._immediate_write(work, what="calendar event update")
        if evt:
            await self._emit("calendar.event_updated", "events", user_id, event_id)
        return evt

    async def move_event(
        self, event_id: str, user_id: str, *, start: float, end: float
    ) -> dict | None:
        return await self.update_event(event_id, user_id, start=start, end=end)

    async def shift_event(
        self, event_id: str, user_id: str, shift_days: int
    ) -> dict | None:
        if shift_days < -36500 or shift_days > 36500:
            raise ValueError("shift_days must be between -36500 and 36500")
        shift = shift_days * 86400
        return await self._change_event(
            event_id, user_id, lambda evt: {"start_ts": evt["start"] + shift, "end_ts": evt["end"] + shift}
        )

    async def delete_event(self, event_id: str, user_id: str) -> dict | None:
        async def work() -> dict | None:
            if await self.get_event(event_id, user_id) is None:
                return None
            await self._set("events", event_id, user_id, {"deleted": 1, "deleted_at": time.time()})
            return await self.get_event(event_id, user_id, include_deleted=True)

        evt = await self._immediate_write(work, what="calendar event delete")
        if evt:
            await self._emit("calendar.event_deleted", "events", user_id, event_id)
        return evt

    async def restore_event(self, event_id: str, user_id: str) -> dict | None:
        """Undo a delete. Raises CalendarGone when the event's calendar no longer exists."""

        async def work() -> dict | None:
            evt = await self.get_event(event_id, user_id, include_deleted=True)
            if evt is None:
                return None
            if await self.get_calendar(evt["calendar_id"], user_id) is None:
                raise CalendarGone("the calendar of this event was deleted")
            await self._set("events", event_id, user_id, {"deleted": 0, "deleted_at": None})
            return await self.get_event(event_id, user_id)

        evt = await self._immediate_write(work, what="calendar event restore")
        if evt:
            await self._emit("calendar.event_updated", "events", user_id, event_id)
        return evt

    # ---------------------------------- SSE emit ----------------------------------

    async def _emit(self, kind: str, entity_type: str, user_id: str, row_id: str) -> None:
        """Say what changed, never what it contains: the stream also reaches the person's agents."""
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
