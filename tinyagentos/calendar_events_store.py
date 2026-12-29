"""The events of :class:`~tinyagentos.calendar_store.CalendarStore` (mixed into it).

Single occurrences of a repeating event are in calendar_series_store.py.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
import uuid
from collections.abc import Callable

from tinyagentos.calendar_recurrence import (
    MAX_OCCURRENCES,
    TooManyOccurrences,
    check_rrule,
    in_range,
    key_of,
    occurrence_key,
)
from tinyagentos.calendar_schema import EVENT_COLUMNS, event_from_row, time_columns, time_from_row
from tinyagentos.calendar_times import EventTime, public_times, shifted

# An event that is not an occurrence of a deleted series.
PARENT_LIVE = (
    "NOT EXISTS (SELECT 1 FROM events p WHERE p.id = events.parent_id AND p.deleted = 1)"
)

# Overlap with the half-open range [start, end). A timed event of no length
# counts when it lies inside; an all-day event is compared by dates.
_IN_RANGE = (
    "((all_day = 0 AND start_ts < ? AND (end_ts > ? OR (end_ts = start_ts AND start_ts >= ?))) "
    "OR (all_day = 1 AND start_date < ? AND end_date > ?))"
)
# A series may reach into the range when it began before the range ends.
_SERIES_BEGUN = "((all_day = 0 AND start_ts < ?) OR (all_day = 1 AND start_date < ?))"


class CalendarGone(Exception):
    """The calendar of a deleted event is deleted too."""


class CalendarNotFound(ValueError):
    """The person has no such calendar."""


class DuplicateUid(Exception):
    """The calendar already has an event with this ical_uid."""


def exdate_keys(values: list[str], when: EventTime, rrule: str) -> str:
    """The stored form of the exdates of an event."""
    if values and not rrule:
        raise ValueError("exdates belong to a repeating event; this one has no rrule")
    return json.dumps(sorted({occurrence_key(v, when) for v in values}))


def _expand(series: list, skip: dict, span) -> list[tuple[float, str, dict]]:
    """Every occurrence of the series rows in *span* that is not left out or changed."""
    out: list[tuple[float, str, dict]] = []
    for row in series:
        event, when = event_from_row(row), time_from_row(row)
        left_out = set(event["exdates"]) | skip.get(event["id"], set())
        for found in in_range(when, event["rrule"], span):
            key = key_of(found)
            if key in left_out:
                continue
            start, end = public_times(found)
            out.append((found.start_ts, event["id"], {**event, "start": start, "end": end, "recurrence_id": key}))
            if len(out) > MAX_OCCURRENCES:
                raise TooManyOccurrences()
    return out


class CalendarEventsMixin:
    async def list_events(
        self,
        user_id: str,
        *,
        span: tuple[float, float, str, str] | None = None,
        calendar_id: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict]:
        """*span* is what :func:`~tinyagentos.calendar_times.parse_range` gives.

        With a span, repeating events come as their occurrences in it.
        """
        where, params = ["user_id = ?"], [user_id]
        if not include_deleted:
            where += ["deleted = 0", PARENT_LIVE]
        if calendar_id is not None:
            where.append("calendar_id = ?")
            params.append(calendar_id)
        base = f"SELECT {EVENT_COLUMNS} FROM events WHERE {' AND '.join(where)}"
        async with self._tx_lock:
            if span is None:
                rows = await (await self._db.execute(f"{base} ORDER BY start_ts, id", params)).fetchall()
                return [event_from_row(r) for r in rows]
            start_ts, end_ts, first_date, after_date = span
            singles = await (await self._db.execute(
                f"{base} AND rrule = '' AND {_IN_RANGE}",
                [*params, end_ts, start_ts, start_ts, after_date, first_date],
            )).fetchall()
            series = await (await self._db.execute(
                f"{base} AND rrule != '' AND {_SERIES_BEGUN}", [*params, end_ts, after_date]
            )).fetchall()
            changed = await (await self._db.execute(
                "SELECT parent_id, recurrence_id FROM events "
                "WHERE user_id = ? AND parent_id != '' AND deleted = 0", (user_id,)
            )).fetchall()
        skip: dict[str, set[str]] = {}
        for parent_id, key in changed:
            skip.setdefault(parent_id, set()).add(key)
        out = [(r[4], r[0], event_from_row(r)) for r in singles]
        if series:  # working out rules takes time: off the event loop
            out += await asyncio.to_thread(_expand, series, skip, span)
            if len(out) - sum(not event["parent_id"] for _, _, event in out[:len(singles)]) > MAX_OCCURRENCES:
                raise TooManyOccurrences()
        return [event for _, _, event in sorted(out, key=lambda item: item[:2])]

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
        rrule: str = "",
        exdates: list[str] | None = None,
        ical_uid: str | None = None,
    ) -> dict:
        event_id = f"evt-{uuid.uuid4().hex[:12]}"
        now = int(time.time())
        rule = await asyncio.to_thread(check_rrule, rrule, when)
        values = {
            "id": event_id, "ical_uid": ical_uid or str(uuid.uuid4()), "calendar_id": calendar_id,
            "user_id": user_id, "title": title, "location": location, "notes": notes,
            "attendees_json": json.dumps(attendees or []), "created_at": now, "updated_at": now,
            "rrule": rule, "exdates": exdate_keys(exdates or [], when, rule),
            "etag": uuid.uuid4().hex, **time_columns(when),
        }

        async def work() -> dict:
            if await self._live_calendar(calendar_id, user_id) is None:
                raise CalendarNotFound("calendar not found")
            await self._insert_event(values, user_id)
            return event_from_row(await self._row("events", EVENT_COLUMNS, event_id, user_id))

        event = await self._immediate_write(work, what="calendar event create")
        await self._emit("calendar.event_created", "events", user_id, event_id)
        return event

    async def _insert_event(self, values: dict, user_id: str) -> None:
        """Inside a transaction: the row, stamped with the calendar's next change_seq."""
        values = {**values, "change_seq": await self._bump(values["calendar_id"], user_id)}
        try:
            await self._db.execute(
                f"INSERT INTO events ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                tuple(values.values()),
            )
        except sqlite3.IntegrityError as exc:
            if "ical_uid" in str(exc):
                raise DuplicateUid("the calendar already has an event with this ical_uid") from None
            raise

    async def _write_event(self, event: dict, user_id: str, fields: dict) -> None:
        """Inside a transaction: change one row, with a new etag and change_seq."""
        source = event["calendar_id"]
        target = fields.get("calendar_id", source)
        if target != source:
            # The calendar it left has to hear that it is gone from there.
            await self._db.execute(
                "INSERT INTO calendar_removals (calendar_id, user_id, event_id, ical_uid, change_seq) "
                "VALUES (?, ?, ?, ?, ?)",
                (source, user_id, event["id"], event["ical_uid"], await self._bump(source, user_id)),
            )
        fields = {**fields, "etag": uuid.uuid4().hex, "change_seq": await self._bump(target, user_id)}
        try:
            await self._write_fields("events", event["id"], user_id, fields)
        except sqlite3.IntegrityError as exc:
            if "ical_uid" in str(exc):
                raise DuplicateUid("that calendar already has an event with this ical_uid") from None
            raise

    async def update_event(
        self,
        event_id: str,
        user_id: str,
        *,
        version: int | None = None,
        if_match: tuple[str, ...] | None = None,
        retime: Callable[[EventTime], EventTime] | None = None,
        title: str | None = None,
        location: str | None = None,
        notes: str | None = None,
        calendar_id: str | None = None,
        attendees: list[dict] | None = None,
        rrule: str | None = None,
        exdates: list[str] | None = None,
    ) -> dict | None:
        """Change an event (all of a series). *retime* gets the stored time and gives the new one."""
        fields = {"title": title, "location": location, "notes": notes, "calendar_id": calendar_id}
        fields = {k: v for k, v in fields.items() if v is not None}
        if attendees is not None:
            fields["attendees_json"] = json.dumps(attendees)

        async def change(event: dict, row) -> dict:
            if event["parent_id"] and (rrule is not None or exdates is not None or calendar_id is not None):
                raise ValueError("one occurrence has no rrule, exdates or calendar of its own")
            if calendar_id is not None and await self._live_calendar(calendar_id, user_id) is None:
                raise CalendarNotFound("calendar not found")
            out = dict(fields)
            old = time_from_row(row)
            new = retime(old) if retime else old
            if retime:
                out.update(time_columns(new))
            rule = event["rrule"]
            if rrule is not None or (retime and rule):
                rule = out["rrule"] = await asyncio.to_thread(
                    check_rrule, rule if rrule is None else rrule, new)
            if event["rrule"]:
                out.update(await self._series_follows(event, user_id, old, new, rule, calendar_id))
            if exdates is not None:
                out["exdates"] = exdate_keys(exdates, new, rule)
                await self._drop_changed(event, user_id, set(json.loads(out["exdates"])))
            if out and event["parent_id"]:  # the series counts as changed too, as in change_occurrence
                series = await self._row("events", EVENT_COLUMNS, event["parent_id"], user_id)
                await self._write_event(event_from_row(series), user_id, {})
            return out

        return await self._change_event(
            event_id, user_id, version, change, "calendar.event_updated", if_match=if_match)

    async def shift_event(
        self, event_id: str, user_id: str, days: int, **precondition
    ) -> dict | None:
        return await self.update_event(
            event_id, user_id, retime=lambda when: shifted(when, days), **precondition
        )

    async def delete_event(
        self, event_id: str, user_id: str, *, version: int | None = None,
        if_match: tuple[str, ...] | None = None,
    ) -> dict | None:
        """Delete an event, a whole series, or (given its own id) one changed occurrence."""
        event = await self.get_event(event_id, user_id)
        if event and event["parent_id"]:
            return await self.delete_occurrence(
                event["parent_id"], user_id, event["recurrence_id"],
                version=version, if_match=if_match, via=event_id)

        async def change(_event: dict, _row) -> dict:
            return {"deleted": 1, "deleted_at": time.time()}

        return await self._change_event(
            event_id, user_id, version, change, "calendar.event_deleted", if_match=if_match)

    async def restore_event(
        self, event_id: str, user_id: str, *, version: int | None = None,
        if_match: tuple[str, ...] | None = None,
    ) -> dict | None:
        """Undo a delete. Raises CalendarGone while the event's calendar is deleted."""
        event = await self.get_event(event_id, user_id, include_deleted=True)
        if event and event["parent_id"]:
            return await self.restore_occurrence(
                event["parent_id"], user_id, event["recurrence_id"],
                version=version, if_match=if_match, via=event_id)

        async def change(event: dict, _row) -> dict:
            if not event["deleted"]:
                return {}
            if await self._live_calendar(event["calendar_id"], user_id) is None:
                raise CalendarGone("the calendar of this event is deleted; restore the calendar first")
            return {"deleted": 0, "deleted_at": None}

        return await self._change_event(
            event_id, user_id, version, change, "calendar.event_updated",
            restoring=True, if_match=if_match)

    async def _change_event(
        self, event_id, user_id, version, change, kind, *, restoring=False, if_match=None
    ):
        return await self._change_row(
            "events", EVENT_COLUMNS, event_from_row, event_id, user_id,
            version=version, change=change, kind=kind, restoring=restoring, if_match=if_match,
        )
