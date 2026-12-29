"""Calendar times: instants, dates, time zones and ranges. No storage, no HTTP.

A timed event is two instants (stored as UTC seconds) plus the IANA time zone
it was made in. An all-day event is two dates, the end exclusive as in
iCalendar; its seconds are UTC midnight of those dates and only order rows.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, available_timezones

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_FIRST_YEAR, _LAST_YEAR = 1900, 2999


@dataclass(frozen=True)
class EventTime:
    all_day: bool
    start_ts: float
    end_ts: float
    start_date: str = ""
    end_date: str = ""
    timezone: str = ""


@lru_cache(maxsize=1)
def _zone_names() -> frozenset[str]:
    return frozenset(available_timezones()) - {"localtime"}


def check_zone(name: str | None) -> str:
    if not name:
        raise ValueError("a timed event needs a tzid (an IANA name such as Europe/London)")
    if name not in _zone_names():
        raise ValueError(f"unknown tzid: {name!r}")
    return name


def _in_years(value: date) -> None:
    if not _FIRST_YEAR <= value.year <= _LAST_YEAR:
        raise ValueError(f"the year must be between {_FIRST_YEAR} and {_LAST_YEAR}")


def parse_instant(value: str) -> datetime:
    """An ISO 8601 date and time that carries its offset."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"invalid ISO datetime: {value!r}") from None
    if parsed.tzinfo is None:
        raise ValueError(f"datetime requires timezone offset: {value!r}")
    _in_years(parsed)
    return parsed


def parse_date(value: str) -> date:
    if not _DATE.fullmatch(value):
        raise ValueError(f"an all-day event takes dates like 2026-12-25, not {value!r}")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"invalid date: {value!r}") from None
    _in_years(parsed)
    return parsed


def _midnight_utc(value: date) -> float:
    return datetime(value.year, value.month, value.day, tzinfo=timezone.utc).timestamp()


def all_day(first: date, after_last: date) -> EventTime:
    if after_last <= first:
        raise ValueError("start must be before end; the end date of an all-day event is the day after it")
    return EventTime(True, _midnight_utc(first), _midnight_utc(after_last),
                     first.isoformat(), after_last.isoformat())


def timed(start_ts: float, end_ts: float, zone: str) -> EventTime:
    if start_ts > end_ts:
        raise ValueError("start must be before or equal to end")
    return EventTime(False, start_ts, end_ts, timezone=zone)


def make_time(*, is_all_day: bool, start: str, end: str, zone: str | None) -> EventTime:
    if is_all_day:
        if zone:
            raise ValueError("an all-day event has no tzid")
        return all_day(parse_date(start), parse_date(end))
    return timed(parse_instant(start).timestamp(), parse_instant(end).timestamp(), check_zone(zone))


def changed_time(
    old: EventTime, *, is_all_day: bool | None, start: str | None, end: str | None, zone: str | None
) -> EventTime:
    """*old* with the given parts replaced."""
    new_all_day = old.all_day if is_all_day is None else is_all_day
    if new_all_day != old.all_day and (start is None or end is None):
        raise ValueError("changing all_day needs both start and end")
    if new_all_day:
        if zone:
            raise ValueError("an all-day event has no tzid")
        return all_day(parse_date(start or old.start_date), parse_date(end or old.end_date))
    return timed(
        old.start_ts if start is None else parse_instant(start).timestamp(),
        old.end_ts if end is None else parse_instant(end).timestamp(),
        check_zone(zone if zone is not None else old.timezone),
    )


def shifted(old: EventTime, days: int) -> EventTime:
    """*old* moved by whole days, at the same local clock time in its zone."""
    if not days:  # working it out again would lose which of two repeated hours it is in
        return old
    step = timedelta(days=days)
    try:
        if old.all_day:
            moved = all_day(parse_date(old.start_date) + step, parse_date(old.end_date) + step)
            parse_date(moved.start_date)
            parse_date(moved.end_date)
            return moved
        zone = ZoneInfo(old.timezone)
        ends = [datetime.fromtimestamp(ts, zone) + step for ts in (old.start_ts, old.end_ts)]
        for value in ends:
            _in_years(value)
    except OverflowError:
        raise ValueError("the event would leave the calendar") from None
    start_ts, end_ts = ends[0].timestamp(), ends[1].timestamp()
    length = old.end_ts - old.start_ts
    # A clock change can put the two local times in the wrong order: keep the length.
    if end_ts < start_ts or (length > 0 and end_ts == start_ts):
        end_ts = start_ts + length
    return timed(start_ts, end_ts, old.timezone)


def public_times(when: EventTime) -> tuple[str, str]:
    """start and end as the API gives them: dates, or ISO times in the event's zone."""
    if when.all_day:
        return when.start_date, when.end_date
    try:
        zone = ZoneInfo(when.timezone)
    except (KeyError, ValueError, OSError):  # a zone this machine no longer knows
        zone = timezone.utc
    return tuple(datetime.fromtimestamp(ts, zone).isoformat() for ts in (when.start_ts, when.end_ts))


def parse_range(start: str, end: str) -> tuple[float, float, str, str]:
    """The half-open range [start, end) as instants and as the dates it touches.

    The dates are those of the offsets the caller sent, so an all-day event
    shows on its own day wherever the person is.
    """
    first, last = parse_instant(start), parse_instant(end)
    if first >= last:
        raise ValueError("start must be before end")
    last_day = (last - timedelta(microseconds=1)).date()
    return first.timestamp(), last.timestamp(), first.date().isoformat(), (last_day + timedelta(days=1)).isoformat()
