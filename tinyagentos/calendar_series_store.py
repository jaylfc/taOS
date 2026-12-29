"""Single occurrences of a repeating event, and the changes feed (mixed into CalendarStore).

A changed or moved occurrence is a row of its own (``parent_id``,
``recurrence_id``); a deleted one is in the series' ``exdates``. Every change
to one occurrence also gives the series a new etag and change_seq, because a
calendar sync sees them as one thing.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Callable

from tinyagentos.calendar_recurrence import at, is_occurrence, occurrence_key, rekeyed
from tinyagentos.calendar_schema import EVENT_COLUMNS, event_from_row, time_columns, time_from_row
from tinyagentos.calendar_times import EventTime

NO_OCCURRENCE = "this event has no such occurrence"


class NoSuchOccurrence(Exception):
    """The series has no occurrence of that name (or it is deleted)."""


class CalendarSeriesMixin:
    async def _changed_rows(self, series_id: str, user_id: str) -> list:
        return await (await self._db.execute(
            f"SELECT {EVENT_COLUMNS} FROM events WHERE parent_id = ? AND user_id = ?",
            (series_id, user_id),
        )).fetchall()

    async def _drop_changed(self, series: dict, user_id: str, keys: set[str]) -> None:
        """Soft-delete the changed occurrences named in *keys*."""
        for row in await self._changed_rows(series["id"], user_id):
            one = event_from_row(row)
            if one["recurrence_id"] in keys and not one["deleted"]:
                await self._write_event(one, user_id, {"deleted": 1, "deleted_at": time.time()})

    async def _series_follows(
        self, series: dict, user_id: str, old: EventTime, new: EventTime, rule: str,
        calendar_id: str | None,
    ) -> dict:
        """What else changes when a series does. Returns columns of the series itself."""
        rows = [event_from_row(r) for r in await self._changed_rows(series["id"], user_id)]
        keys = series["exdates"] + [r["recurrence_id"] for r in rows]
        if not rule:  # no longer repeats: the changed occurrences are put away
            await self._drop_changed(series, user_id, {r["recurrence_id"] for r in rows})
            return {"exdates": "[]"}
        if old.all_day != new.all_day and keys:
            raise ValueError(
                "this repeating event has changed or deleted occurrences, so all_day cannot change")
        names = rekeyed(keys, old, new) if old != new and keys else {}
        for one in rows:
            # A shift can give one row the name another still has: free them all first.
            if names.get(one["recurrence_id"], one["recurrence_id"]) != one["recurrence_id"]:
                await self._db.execute(
                    "UPDATE events SET recurrence_id = '~' || id WHERE id = ? AND user_id = ?",
                    (one["id"], user_id))
        for one in rows:
            fields = {}
            if names.get(one["recurrence_id"], one["recurrence_id"]) != one["recurrence_id"]:
                fields["recurrence_id"] = names[one["recurrence_id"]]
            if calendar_id is not None and calendar_id != one["calendar_id"]:
                fields["calendar_id"] = calendar_id
            if fields:
                await self._write_event(one, user_id, fields)
        return {"exdates": json.dumps([names.get(k, k) for k in series["exdates"]])}

    async def _occurrence_write(
        self, series_id: str, user_id: str, occurrence: str, work, *, version, if_match, via, kind
    ) -> dict | None:
        """Run *work(series, when, key, changed_row)* in one transaction.

        *via* is the changed occurrence the caller addressed, whose version and
        etag are then the ones checked; else the series' are.
        """
        from tinyagentos.calendar_store import check_unchanged

        async def write() -> dict | None:
            row = await self._row("events", EVENT_COLUMNS, series_id, user_id)
            series = event_from_row(row) if row else None
            if series is None or series["deleted"]:
                return None
            named = await self._row("events", EVENT_COLUMNS, via, user_id) if via else row
            check_unchanged(event_from_row(named), version, if_match)
            if not series["rrule"]:
                raise ValueError("this event does not repeat, so it has no occurrence to name")
            when = time_from_row(row)
            # The series may have moved since the caller read the occurrence: its row has the name of now.
            key = event_from_row(named)["recurrence_id"] if via else occurrence_key(occurrence, when)
            changed = next((
                event_from_row(r) for r in await self._changed_rows(series_id, user_id)
                if event_from_row(r)["recurrence_id"] == key), None)
            if changed is None and not await asyncio.to_thread(is_occurrence, when, series["rrule"], key):
                raise NoSuchOccurrence(NO_OCCURRENCE)
            return await work(series, when, key, changed)

        result = await self._immediate_write(write, what="calendar occurrence change")
        if result:
            await self._emit(kind, "events", user_id, series_id)
        return result

    async def change_occurrence(
        self,
        series_id: str,
        user_id: str,
        occurrence: str,
        *,
        version: int | None = None,
        if_match: tuple[str, ...] | None = None,
        retime: Callable[[EventTime], EventTime] | None = None,
        title: str | None = None,
        location: str | None = None,
        notes: str | None = None,
        attendees: list[dict] | None = None,
    ) -> dict | None:
        """Change or move one occurrence. Returns its own row."""
        fields = {"title": title, "location": location, "notes": notes}
        fields = {k: v for k, v in fields.items() if v is not None}
        if attendees is not None:
            fields["attendees_json"] = json.dumps(attendees)

        async def work(series: dict, when: EventTime, key: str, changed: dict | None) -> dict:
            live = changed is not None and not changed["deleted"]
            if not live and key in series["exdates"]:
                raise NoSuchOccurrence(NO_OCCURRENCE)
            if live:
                row = await self._row("events", EVENT_COLUMNS, changed["id"], user_id)
                base = time_from_row(row)
                columns = dict(fields)
            else:
                base = at(when, key)
                columns = {
                    "title": series["title"], "location": series["location"], "notes": series["notes"],
                    "attendees_json": json.dumps(series["attendees"]), **time_columns(base), **fields,
                }
            if retime:
                columns.update(time_columns(retime(base)))
            if changed is None:
                one_id, now = f"evt-{uuid.uuid4().hex[:12]}", int(time.time())
                await self._insert_event({
                    **columns, "id": one_id, "user_id": user_id, "calendar_id": series["calendar_id"],
                    "ical_uid": series["ical_uid"], "parent_id": series["id"], "recurrence_id": key,
                    "etag": uuid.uuid4().hex, "created_at": now, "updated_at": now,
                }, user_id)
            else:
                one_id = changed["id"]
                if not live:
                    columns.update(deleted=0, deleted_at=None)
                await self._write_event(changed, user_id, columns)
            await self._write_event(series, user_id, {})
            return event_from_row(await self._row("events", EVENT_COLUMNS, one_id, user_id))

        return await self._occurrence_write(
            series_id, user_id, occurrence, work,
            version=version, if_match=if_match, via=None, kind="calendar.event_updated")

    async def delete_occurrence(
        self, series_id: str, user_id: str, occurrence: str, *, version: int | None = None,
        if_match: tuple[str, ...] | None = None, via: str | None = None,
    ) -> dict | None:
        """Leave one occurrence out. Returns the series."""

        async def work(series: dict, _when, key: str, _changed) -> dict:
            if key in series["exdates"]:
                raise NoSuchOccurrence(NO_OCCURRENCE)
            await self._drop_changed(series, user_id, {key})
            exdates = json.dumps(sorted({*series["exdates"], key}))
            await self._write_event(series, user_id, {"exdates": exdates})
            return event_from_row(await self._row("events", EVENT_COLUMNS, series_id, user_id))

        return await self._occurrence_write(
            series_id, user_id, occurrence, work,
            version=version, if_match=if_match, via=via, kind="calendar.event_updated")

    async def restore_occurrence(
        self, series_id: str, user_id: str, occurrence: str, *, version: int | None = None,
        if_match: tuple[str, ...] | None = None, via: str | None = None,
    ) -> dict | None:
        """Undo delete_occurrence. Returns the series."""

        async def work(series: dict, _when, key: str, changed: dict | None) -> dict:
            if key in series["exdates"]:
                if changed and changed["deleted"]:
                    await self._write_event(changed, user_id, {"deleted": 0, "deleted_at": None})
                exdates = json.dumps([k for k in series["exdates"] if k != key])
                await self._write_event(series, user_id, {"exdates": exdates})
            return event_from_row(await self._row("events", EVENT_COLUMNS, series_id, user_id))

        return await self._occurrence_write(
            series_id, user_id, occurrence, work,
            version=version, if_match=if_match, via=via, kind="calendar.event_updated")

    async def changes(self, calendar_id: str, user_id: str, since: int) -> dict | None:
        """What changed in one calendar after change_seq *since*, deleted events included."""
        async with self._tx_lock:
            calendar = await self._live_calendar(calendar_id, user_id)
            if calendar is None:
                return None
            events = await (await self._db.execute(
                f"SELECT {EVENT_COLUMNS} FROM events WHERE calendar_id = ? AND user_id = ? "
                "AND change_seq > ? ORDER BY change_seq, id", (calendar_id, user_id, since),
            )).fetchall()
            # An event that left and came back is not removed.
            removed = await (await self._db.execute(
                "SELECT event_id, ical_uid, MAX(change_seq) FROM calendar_removals r "
                "WHERE calendar_id = ? AND user_id = ? AND change_seq > ? AND NOT EXISTS "
                "(SELECT 1 FROM events e WHERE e.id = r.event_id AND e.calendar_id = r.calendar_id) "
                "GROUP BY event_id ORDER BY 3, 1", (calendar_id, user_id, since),
            )).fetchall()
        return {
            "calendar_id": calendar_id,
            "change_seq": calendar["change_seq"],
            "events": [event_from_row(r) for r in events],
            "removed": [{"id": r[0], "ical_uid": r[1], "change_seq": r[2]} for r in removed],
        }
