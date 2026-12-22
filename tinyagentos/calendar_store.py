"""Calendar store: per-user calendars and events."""

from __future__ import annotations

import time
import uuid

from tinyagentos.base_store import BaseStore


CALENDAR_SCHEMA = """
CREATE TABLE IF NOT EXISTS calendars (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#6EA8FE',
    description TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_calendars_user ON calendars(user_id);
"""

EVENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '',
    calendar_id TEXT NOT NULL,
    title TEXT NOT NULL,
    start TEXT NOT NULL,
    end TEXT NOT NULL,
    all_day INTEGER NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    attendees TEXT NOT NULL DEFAULT '[]',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id);
CREATE INDEX IF NOT EXISTS idx_events_calendar ON events(calendar_id);
CREATE INDEX IF NOT EXISTS idx_events_range ON events(start, end);
"""


def _row_to_calendar(row) -> dict:
    return {
        "id": row[0],
        "user_id": row[1],
        "name": row[2],
        "color": row[3],
        "description": row[4],
        "created_at": row[5],
        "updated_at": row[6],
    }


def _row_to_event(row) -> dict:
    import json
    return {
        "id": row[0],
        "user_id": row[1],
        "calendar_id": row[2],
        "title": row[3],
        "start": row[4],
        "end": row[5],
        "all_day": bool(row[6]),
        "description": row[7],
        "location": row[8],
        "attendees": json.loads(row[9] or "[]"),
        "created_at": row[10],
        "updated_at": row[11],
    }


class CalendarStore(BaseStore):
    SCHEMA = CALENDAR_SCHEMA + EVENT_SCHEMA

    # ---- Calendars ----

    async def list_calendars(self, user_id: str) -> list[dict]:
        cur = await self._db.execute(
            "SELECT id, user_id, name, color, description, created_at, updated_at "
            "FROM calendars WHERE user_id = ? ORDER BY name",
            (user_id,),
        )
        return [_row_to_calendar(r) for r in await cur.fetchall()]

    async def get_calendar(self, cal_id: str, user_id: str) -> dict | None:
        cur = await self._db.execute(
            "SELECT id, user_id, name, color, description, created_at, updated_at "
            "FROM calendars WHERE id = ? AND user_id = ?",
            (cal_id, user_id),
        )
        row = await cur.fetchone()
        return _row_to_calendar(row) if row else None

    async def create_calendar(
        self,
        *,
        user_id: str,
        name: str,
        color: str = "#6EA8FE",
        description: str = "",
    ) -> dict:
        cal_id = str(uuid.uuid4())
        now = int(time.time())
        await self._db.execute(
            "INSERT INTO calendars (id, user_id, name, color, description, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (cal_id, user_id, name, color, description, now, now),
        )
        await self._db.commit()
        return await self.get_calendar(cal_id, user_id)

    async def update_calendar(self, cal_id: str, user_id: str, updates: dict) -> dict:
        if not updates:
            return await self.get_calendar(cal_id, user_id)

        set_parts = []
        params = []
        for k, v in updates.items():
            if k in ("name", "color", "description"):
                set_parts.append(f"{k} = ?")
                params.append(v)
        if not set_parts:
            return await self.get_calendar(cal_id, user_id)

        params.extend([int(time.time()), cal_id, user_id])
        await self._db.execute(
            f"UPDATE calendars SET {', '.join(set_parts)}, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            params,
        )
        await self._db.commit()
        return await self.get_calendar(cal_id, user_id)

    async def delete_calendar(self, cal_id: str, user_id: str) -> None:
        # Also delete all events in this calendar
        await self._db.execute(
            "DELETE FROM events WHERE calendar_id = ? AND user_id = ?",
            (cal_id, user_id),
        )
        await self._db.execute(
            "DELETE FROM calendars WHERE id = ? AND user_id = ?",
            (cal_id, user_id),
        )
        await self._db.commit()

    # ---- Events ----

    async def list_events(
        self,
        *,
        user_id: str,
        start: str,
        end: str,
        calendar_id: str | None = None,
    ) -> list[dict]:
        params = [user_id, start, end]
        where = "user_id = ? AND start < ? AND end > ?"
        if calendar_id:
            where += " AND calendar_id = ?"
            params.append(calendar_id)

        cur = await self._db.execute(
            f"SELECT id, user_id, calendar_id, title, start, end, all_day, "
            f"description, location, attendees, created_at, updated_at "
            f"FROM events WHERE {where} ORDER BY start",
            params,
        )
        return [_row_to_event(r) for r in await cur.fetchall()]

    async def get_event(self, event_id: str, user_id: str) -> dict | None:
        cur = await self._db.execute(
            "SELECT id, user_id, calendar_id, title, start, end, all_day, "
            "description, location, attendees, created_at, updated_at "
            "FROM events WHERE id = ? AND user_id = ?",
            (event_id, user_id),
        )
        row = await cur.fetchone()
        return _row_to_event(row) if row else None

    async def create_event(
        self,
        *,
        user_id: str,
        calendar_id: str,
        title: str,
        start: str,
        end: str,
        all_day: bool = False,
        description: str = "",
        location: str = "",
        attendees: list[str] | None = None,
    ) -> dict:
        import json
        ev_id = str(uuid.uuid4())
        now = int(time.time())
        await self._db.execute(
            "INSERT INTO events (id, user_id, calendar_id, title, start, end, all_day, "
            "description, location, attendees, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ev_id,
                user_id,
                calendar_id,
                title,
                start,
                end,
                1 if all_day else 0,
                description,
                location,
                json.dumps(attendees or []),
                now,
                now,
            ),
        )
        await self._db.commit()
        return await self.get_event(ev_id, user_id)

    async def update_event(self, event_id: str, user_id: str, updates: dict) -> dict:
        if not updates:
            return await self.get_event(event_id, user_id)

        import json
        set_parts = []
        params = []
        allowed = {
            "calendar_id",
            "title",
            "start",
            "end",
            "all_day",
            "description",
            "location",
            "attendees",
        }
        for k, v in updates.items():
            if k in allowed:
                if k == "all_day":
                    set_parts.append("all_day = ?")
                    params.append(1 if v else 0)
                elif k == "attendees":
                    set_parts.append("attendees = ?")
                    params.append(json.dumps(v))
                else:
                    set_parts.append(f"{k} = ?")
                    params.append(v)

        if not set_parts:
            return await self.get_event(event_id, user_id)

        params.extend([int(time.time()), event_id, user_id])
        await self._db.execute(
            f"UPDATE events SET {', '.join(set_parts)}, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            params,
        )
        await self._db.commit()
        return await self.get_event(event_id, user_id)

    async def delete_event(self, event_id: str, user_id: str) -> None:
        await self._db.execute(
            "DELETE FROM events WHERE id = ? AND user_id = ?",
            (event_id, user_id),
        )
        await self._db.commit()
