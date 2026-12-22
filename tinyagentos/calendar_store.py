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
        if is_default:
            await self._db.execute(
                "UPDATE calendars SET is_default = 0 WHERE user_id = ?", (user_id,)
            )
        await self._db.execute(
            f"INSERT INTO calendars ({_CAL_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                calendar_id,
                user_id,
                name,
                color,
                description,
                1 if is_default else 0,
                now,
                now,
            ),
        )
        await self._db.commit()
        cal = await self.get_calendar(calendar_id, user_id)
        assert cal is not None
        if self._event_bus:
            await self._emit("calendar.event_created", "calendars", user_id, cal)
        return cal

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
        cal = await self.get_calendar(calendar_id, user_id)
        if cal is None:
            return None
        updates = []
        params = []
        if name is not None:
            updates.append("name = ?")
            params.append(name)
        if color is not None:
            updates.append("color = ?")
            params.append(color)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if is_default is not None:
            updates.append("is_default = ?")
            params.append(1 if is_default else 0)
            if is_default:
                await self._db.execute(
                    "UPDATE calendars SET is_default = 0 WHERE user_id = ?", (user_id,)
                )
        if not updates:
            return cal
        updates.append("updated_at = ?")
        params.append(int(time.time()))
        params.extend([calendar_id, user_id])
        await self._db.execute(
            f"UPDATE calendars SET {', '.join(updates)} WHERE id = ? AND user_id = ?",
            params,
        )
        await self._db.commit()
        cal = await self.get_calendar(calendar_id, user_id)
        if cal and self._event_bus:
            await self._emit("calendar.event_updated", "calendars", user_id, cal)
        return cal

    async def delete_calendar(self, calendar_id: str, user_id: str) -> bool:
        cursor = await self._db.execute(
            "DELETE FROM calendars WHERE id = ? AND user_id = ?", (calendar_id, user_id)
        )
        await self._db.commit()
        deleted = cursor.rowcount > 0
        if deleted and self._event_bus:
            await self._emit("calendar.event_deleted", "calendars", user_id, {"id": calendar_id})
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
        cal = await self.get_calendar(calendar_id, user_id)
        if cal is None:
            raise ValueError("calendar not found")
        event_id = f"evt-{uuid.uuid4().hex[:12]}"
        now = int(time.time())
        attendees_json = json.dumps(attendees or [])
        await self._db.execute(
            f"INSERT INTO events ({_EVT_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)",
            (
                event_id,
                calendar_id,
                user_id,
                title,
                start,
                end,
                1 if all_day else 0,
                location,
                notes,
                attendees_json,
                now,
                now,
            ),
        )
        await self._db.commit()
        evt = await self.get_event(event_id, user_id)
        assert evt is not None
        if self._event_bus:
            await self._emit("calendar.event_created", "events", user_id, evt)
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
        evt = await self.get_event(event_id, user_id)
        if evt is None:
            return None
        updates = []
        params = []
        if title is not None:
            updates.append("title = ?")
            params.append(title)
        if start is not None:
            updates.append("start_ts = ?")
            params.append(start)
        if end is not None:
            updates.append("end_ts = ?")
            params.append(end)
        if all_day is not None:
            updates.append("all_day = ?")
            params.append(1 if all_day else 0)
        if location is not None:
            updates.append("location = ?")
            params.append(location)
        if notes is not None:
            updates.append("notes = ?")
            params.append(notes)
        if attendees is not None:
            updates.append("attendees_json = ?")
            params.append(json.dumps(attendees))
        if not updates:
            return evt
        updates.append("updated_at = ?")
        params.append(int(time.time()))
        params.extend([event_id, user_id])
        await self._db.execute(
            f"UPDATE events SET {', '.join(updates)} WHERE id = ? AND user_id = ?", params
        )
        await self._db.commit()
        evt = await self.get_event(event_id, user_id)
        if evt and self._event_bus:
            await self._emit("calendar.event_updated", "events", user_id, evt)
        return evt

    async def move_event(
        self, event_id: str, user_id: str, *, start: float, end: float
    ) -> dict | None:
        return await self.update_event(event_id, user_id, start=start, end=end)

    async def shift_event(
        self, event_id: str, user_id: str, shift_days: int
    ) -> dict | None:
        evt = await self.get_event(event_id, user_id)
        if evt is None:
            return None
        shift_seconds = shift_days * 86400
        new_start = evt["start"] + shift_seconds
        new_end = evt["end"] + shift_seconds
        return await self.move_event(event_id, user_id, start=new_start, end=new_end)

    async def delete_event(self, event_id: str, user_id: str) -> dict | None:
        evt = await self.get_event(event_id, user_id)
        if evt is None:
            return None
        now = time.time()
        await self._db.execute(
            "UPDATE events SET deleted = 1, deleted_at = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (now, int(now), event_id, user_id),
        )
        await self._db.commit()
        evt = await self.get_event(event_id, user_id, include_deleted=True)
        if evt and self._event_bus:
            await self._emit("calendar.event_deleted", "events", user_id, evt)
        return evt

    async def restore_event(self, event_id: str, user_id: str) -> dict | None:
        await self._db.execute(
            "UPDATE events SET deleted = 0, deleted_at = NULL, updated_at = ? WHERE id = ? AND user_id = ?",
            (int(time.time()), event_id, user_id),
        )
        await self._db.commit()
        evt = await self.get_event(event_id, user_id)
        if evt and self._event_bus:
            await self._emit("calendar.event_updated", "events", user_id, evt)
        return evt

    # ---------------------------------- SSE emit ----------------------------------

    async def _emit(self, kind: str, entity_type: str, user_id: str, payload: dict) -> None:
        if self._event_bus is None:
            return
        channel = f"user:{user_id}"
        await self._event_bus.publish_to(
            channel,
            SystemEvent(
                kind=kind,
                source="calendar",
                targets=[channel],
                payload={"entity_type": entity_type, **payload},
            ),
        )
