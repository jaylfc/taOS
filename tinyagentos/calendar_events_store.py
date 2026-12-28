"""The events of :class:`~tinyagentos.calendar_store.CalendarStore` (mixed into it)."""
from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable

from tinyagentos.calendar_schema import EVENT_COLUMNS, event_from_row, time_columns, time_from_row
from tinyagentos.calendar_times import EventTime, shifted


class CalendarGone(Exception):
    """The calendar of a deleted event is deleted too."""


class CalendarNotFound(ValueError):
    """The person has no such calendar."""


# Overlap with the half-open range [start, end). A timed event of no length
# counts when it lies inside; an all-day event is compared by dates.
_IN_RANGE = (
    "((all_day = 0 AND start_ts < ? AND (end_ts > ? OR (end_ts = start_ts AND start_ts >= ?))) "
    "OR (all_day = 1 AND start_date < ? AND end_date > ?))"
)


class CalendarEventsMixin:
    async def list_events(
        self,
        user_id: str,
        *,
        span: tuple[float, float, str, str] | None = None,
        calendar_id: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict]:
        """*span* is what :func:`~tinyagentos.calendar_times.parse_range` gives."""
        where, params = ["user_id = ?"], [user_id]
        if not include_deleted:
            where.append("deleted = 0")
        if span is not None:
            start_ts, end_ts, first_date, after_date = span
            where.append(_IN_RANGE)
            params += [end_ts, start_ts, start_ts, after_date, first_date]
        if calendar_id is not None:
            where.append("calendar_id = ?")
            params.append(calendar_id)
        sql = f"SELECT {EVENT_COLUMNS} FROM events WHERE {' AND '.join(where)} ORDER BY start_ts, id"
        async with self._tx_lock:
            rows = await (await self._db.execute(sql, params)).fetchall()
        return [event_from_row(r) for r in rows]

    async def get_event(self, event_id: str, user_id: str, include_deleted: bool = False) -> dict | None:
        async with self._tx_lock:
            row = await self._row("events", EVENT_COLUMNS, event_id, user_id)
        event = event_from_row(row) if row else None
        if event is None or (event["deleted"] and not include_deleted):
            return None
        return event

    async def create_event(
        self,
        *,
        user_id: str,
        calendar_id: str,
        title: str,
        when: EventTime,
        location: str = "",
        notes: str = "",
        attendees: list[dict] | None = None,
    ) -> dict:
        event_id = f"evt-{uuid.uuid4().hex[:12]}"
        now = int(time.time())
        values = {
            "id": event_id, "uid": str(uuid.uuid4()), "calendar_id": calendar_id, "user_id": user_id,
            "title": title, "location": location, "notes": notes,
            "attendees_json": json.dumps(attendees or []), "created_at": now, "updated_at": now,
            **time_columns(when),
        }

        async def work() -> dict:
            if await self._live_calendar(calendar_id, user_id) is None:
                raise CalendarNotFound("calendar not found")
            await self._db.execute(
                f"INSERT INTO events ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                tuple(values.values()),
            )
            return event_from_row(await self._row("events", EVENT_COLUMNS, event_id, user_id))

        event = await self._immediate_write(work, what="calendar event create")
        await self._emit("calendar.event_created", "events", user_id, event_id)
        return event

    async def update_event(
        self,
        event_id: str,
        user_id: str,
        *,
        version: int | None = None,
        retime: Callable[[EventTime], EventTime] | None = None,
        title: str | None = None,
        location: str | None = None,
        notes: str | None = None,
        calendar_id: str | None = None,
        attendees: list[dict] | None = None,
    ) -> dict | None:
        """Change an event. *retime* gets the stored time and gives the new one."""
        fields = {"title": title, "location": location, "notes": notes, "calendar_id": calendar_id}
        fields = {k: v for k, v in fields.items() if v is not None}
        if attendees is not None:
            fields["attendees_json"] = json.dumps(attendees)

        async def change(_event: dict, row) -> dict:
            if calendar_id is not None and await self._live_calendar(calendar_id, user_id) is None:
                raise CalendarNotFound("calendar not found")
            return {**fields, **(time_columns(retime(time_from_row(row))) if retime else {})}

        return await self._change_event(event_id, user_id, version, change, "calendar.event_updated")

    async def shift_event(
        self, event_id: str, user_id: str, days: int, *, version: int | None = None
    ) -> dict | None:
        return await self.update_event(
            event_id, user_id, version=version, retime=lambda when: shifted(when, days)
        )

    async def delete_event(
        self, event_id: str, user_id: str, *, version: int | None = None
    ) -> dict | None:
        async def change(_event: dict, _row) -> dict:
            return {"deleted": 1, "deleted_at": time.time()}

        return await self._change_event(event_id, user_id, version, change, "calendar.event_deleted")

    async def restore_event(
        self, event_id: str, user_id: str, *, version: int | None = None
    ) -> dict | None:
        """Undo a delete. Raises CalendarGone while the event's calendar is deleted."""

        async def change(event: dict, _row) -> dict:
            if not event["deleted"]:
                return {}
            if await self._live_calendar(event["calendar_id"], user_id) is None:
                raise CalendarGone("the calendar of this event is deleted; restore the calendar first")
            return {"deleted": 0, "deleted_at": None}

        return await self._change_event(
            event_id, user_id, version, change, "calendar.event_updated", restoring=True
        )

    async def _change_event(self, event_id, user_id, version, change, kind, *, restoring=False):
        return await self._change_row(
            "events", EVENT_COLUMNS, event_from_row, event_id, user_id,
            version=version, change=change, kind=kind, restoring=restoring,
        )
