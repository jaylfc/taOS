"""Tables of the calendar, their upgrade, and rows as the API gives them.

Columns that came after the first version are added by :func:`upgrade` and by
nothing else, so a new and an upgraded database take the same path.
"""
from __future__ import annotations

import json

from tinyagentos.calendar_times import EventTime, public_times

SCHEMA = """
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

_ADDED = {
    "calendars": {
        "version": "INTEGER NOT NULL DEFAULT 1",
        "deleted": "INTEGER NOT NULL DEFAULT 0",
        "deleted_at": "REAL",
    },
    "events": {
        "uid": "TEXT NOT NULL DEFAULT ''",
        "version": "INTEGER NOT NULL DEFAULT 1",
        "timezone": "TEXT NOT NULL DEFAULT ''",
        "start_date": "TEXT NOT NULL DEFAULT ''",
        "end_date": "TEXT NOT NULL DEFAULT ''",
        # Kept for repeating events. Nothing reads or writes it yet.
        "rrule": "TEXT NOT NULL DEFAULT ''",
    },
}

# Rows of the first version: no uid, no zone (the offset was not kept, so UTC),
# and all-day events as instants. Their dates are the UTC midnights nearest to
# the stored start and end, which is right for any offset under 12 hours.
_FILL = (
    "UPDATE events SET uid = id WHERE uid = ''",
    "UPDATE events SET timezone = 'UTC' WHERE all_day = 0 AND timezone = ''",
    "UPDATE events SET start_date = date(start_ts + 43200, 'unixepoch'), "
    "end_date = max(date(end_ts + 43200, 'unixepoch'), date(start_ts + 43200, 'unixepoch', '+1 day')) "
    "WHERE all_day = 1 AND start_date = ''",
)


async def upgrade(db) -> None:
    """Add what a table lacks, in one transaction, and fill it for old rows."""
    await db.execute("BEGIN IMMEDIATE")
    try:
        for table, columns in _ADDED.items():
            have = {r[1] for r in await (await db.execute(f"PRAGMA table_info({table})")).fetchall()}
            for name, declared in columns.items():
                if name not in have:
                    await db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declared}")
        for statement in _FILL:
            await db.execute(statement)
        await db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_events_uid ON events(user_id, uid)")
        await db.commit()
    except BaseException:
        await db.rollback()
        raise


CALENDAR_COLUMNS = (
    "id, user_id, name, color, description, is_default, created_at, updated_at, "
    "version, deleted, deleted_at"
)
EVENT_COLUMNS = (
    "id, calendar_id, user_id, title, start_ts, end_ts, all_day, location, notes, attendees_json, "
    "deleted, deleted_at, created_at, updated_at, uid, version, timezone, start_date, end_date, rrule"
)


def calendar_from_row(row) -> dict:
    out = dict(zip(CALENDAR_COLUMNS.split(", "), row))
    out["is_default"] = bool(out["is_default"])
    out["deleted"] = bool(out["deleted"])
    return out


def time_from_row(row) -> EventTime:
    """The stored time of an ``EVENT_COLUMNS`` row."""
    out = dict(zip(EVENT_COLUMNS.split(", "), row))
    return EventTime(bool(out["all_day"]), out["start_ts"], out["end_ts"],
                     out["start_date"], out["end_date"], out["timezone"])


def event_from_row(row) -> dict:
    out = dict(zip(EVENT_COLUMNS.split(", "), row))
    when = time_from_row(row)
    for column in ("start_ts", "end_ts", "start_date", "end_date"):
        del out[column]
    out["start"], out["end"] = public_times(when)
    out["all_day"] = when.all_day
    out["deleted"] = bool(out["deleted"])
    out["attendees"] = json.loads(out.pop("attendees_json") or "[]")
    return out


def time_columns(when: EventTime) -> dict:
    return {
        "all_day": int(when.all_day), "start_ts": when.start_ts, "end_ts": when.end_ts,
        "start_date": when.start_date, "end_date": when.end_date, "timezone": when.timezone,
    }
