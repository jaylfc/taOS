"""Repeating events: which rules are taken, and when the occurrences are.

icalendar reads a rule and recurring-ical-events expands it. Only rules that
surely come to an end are let through to them: some (INTERVAL=0, 30 February)
make the expander run for good.

An occurrence is named by the start the rule gave it (its ``recurrence_id``):
a date for an all-day series, else that instant written in UTC. The name stays
when the occurrence is moved.
"""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import icalendar
import recurring_ical_events

from tinyagentos.calendar_times import EventTime, all_day, parse_date, parse_instant, timed

MAX_OCCURRENCES = 2000
# The library compares wall times, and one in the missing spring hour sorts
# before the instant it becomes: start looking a day early and filter here.
_MARGIN = timedelta(days=1)
_WINDOW, _LONGEST_WINDOW = timedelta(days=64), timedelta(days=366 * 40)
_LAST_YEAR = 9900  # room for one more window before dates run out
_FREQS = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
_PARTS = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}
_DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_MONTH_DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


class TooManyOccurrences(ValueError):
    def __init__(self):
        super().__init__(f"more than {MAX_OCCURRENCES} occurrences; ask for a shorter range")


def _refuse(why: str):
    raise ValueError(f"the repeat rule is not valid: {why}")


def _numbers(parts: dict, name: str, low: int, high: int) -> list[int]:
    try:
        values = [int(v) for v in parts[name].split(",")]
    except ValueError:
        _refuse(f"{name} takes whole numbers")
    if any(v == 0 or not low <= v <= high for v in values):
        _refuse(f"{name} must be between {low} and {high} and not 0")
    return values


def _check_parts(text: str, is_all_day: bool) -> None:
    pairs = [p.split("=", 1) for p in text.split(";")]
    if any(len(p) != 2 or not p[1] for p in pairs) or len({p[0] for p in pairs}) != len(pairs):
        _refuse("it must read like FREQ=WEEKLY;BYDAY=MO, each part once")
    parts = dict(pairs)
    unknown = sorted(set(parts) - _PARTS)
    if unknown:
        _refuse(f"{', '.join(unknown)} is not supported")
    freq = parts.get("FREQ")
    if freq not in _FREQS:
        _refuse("FREQ must be DAILY, WEEKLY, MONTHLY or YEARLY")
    interval = _numbers(parts, "INTERVAL", 1, 999)[0] if "INTERVAL" in parts else 1
    if "COUNT" in parts:
        _numbers(parts, "COUNT", 1, 10000)
        if "UNTIL" in parts:
            _refuse("it takes COUNT or UNTIL, not both")
    if "UNTIL" in parts:
        layout = "%Y%m%d" if is_all_day else "%Y%m%dT%H%M%SZ"
        try:
            datetime.strptime(parts["UNTIL"], layout)
        except ValueError:
            _refuse("UNTIL must be a date like 20271231 for all-day events, "
                    "else a UTC time like 20271231T235959Z")
    if freq == "DAILY" and interval > 1 and any(p.startswith("BY") for p in parts):
        _refuse("a rule every few days takes no BY parts")
    if "WKST" in parts and parts["WKST"] not in _DAYS:
        _refuse("WKST must be a weekday such as MO")
    if "BYDAY" in parts:
        most = {"MONTHLY": 5, "YEARLY": 53}.get(freq, 0)
        for value in parts["BYDAY"].split(","):
            number, day = value[:-2], value[-2:]
            if day not in _DAYS:
                _refuse("BYDAY takes weekdays such as MO or 1FR")
            if number:
                try:
                    ordinal = int(number)
                except ValueError:
                    _refuse("BYDAY takes weekdays such as MO or 1FR")
                if not 0 < abs(ordinal) <= most:
                    _refuse(f"{value} does not exist in a {freq.lower()} rule")
    months = _numbers(parts, "BYMONTH", 1, 12) if "BYMONTH" in parts else range(1, 13)
    if "BYMONTHDAY" in parts:
        days = _numbers(parts, "BYMONTHDAY", -31, 31)
        if not any(abs(d) <= _MONTH_DAYS[m - 1] for d in days for m in months):
            _refuse("no month it names has such a day")
    if "BYSETPOS" in parts:
        if freq not in ("MONTHLY", "YEARLY") or not ({"BYDAY", "BYMONTHDAY"} & set(parts)):
            _refuse("BYSETPOS needs a monthly or yearly rule with BYDAY or BYMONTHDAY")
        _numbers(parts, "BYSETPOS", -5, 5)


def check_rrule(value: str, when: EventTime) -> str:
    """*value* in its stored form ('' = no repeat), or ValueError with a sentence."""
    text = value.strip().upper()
    if not text:
        return ""
    if any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789=;,+-" for c in text):
        _refuse("it has characters a rule never has")
    _check_parts(text, when.all_day)
    try:
        next(iter(_walk(when, text, _start_of(when))), None)
    except Exception:  # whatever the library raises, the answer is the same
        _refuse("it cannot be worked out")
    return text


def _start_of(when: EventTime) -> date | datetime:
    if when.all_day:
        return parse_date(when.start_date)
    return datetime.fromtimestamp(when.start_ts, ZoneInfo(when.timezone))


def _walk(when: EventTime, rrule: str, after: date | datetime) -> Iterator[date | datetime]:
    """The starts the rule gives, from *after* on, as the library has them."""
    start = _start_of(when)
    if when.all_day:
        end = parse_date(when.end_date)
    else:
        end = datetime.fromtimestamp(when.end_ts, ZoneInfo(when.timezone))
    event = icalendar.Event()
    event.add("uid", "series")
    event.add("dtstart", start)
    event.add("dtend", end)
    event["rrule"] = icalendar.vRecur.from_ical(rrule)
    calendar = icalendar.Calendar()
    calendar.add_component(event)
    query = recurring_ical_events.of(calendar)
    # Not query.after(): it halves its step down to 15 minutes while it finds
    # something and works the rule out anew each time, minutes for a daily event.
    size, seen = _WINDOW, set()
    low = max(after, start - (end - start) - _MARGIN)  # nothing before the first one
    while low.year < _LAST_YEAR:
        high = low + size
        found = sorted(event["dtstart"].dt for event in query.between(low, high))
        for one in found:
            if one not in seen:  # one that lies across the border is in both windows
                seen.add(one)
                yield one
        if not found:
            size = min(size * 2, _LONGEST_WINDOW)
        elif len(found) > 100:
            size = max(size / 2, _MARGIN)
        low = high


def key_of(when: EventTime) -> str:
    if when.all_day:
        return when.start_date
    return datetime.fromtimestamp(when.start_ts, timezone.utc).isoformat()


def occurrence_key(value: str, series: EventTime) -> str:
    """The stored name of the occurrence a caller wrote (any offset)."""
    if series.all_day:
        return parse_date(value).isoformat()
    return datetime.fromtimestamp(parse_instant(value).timestamp(), timezone.utc).isoformat()


def at(series: EventTime, key: str) -> EventTime:
    """The time the rule gives the occurrence *key*: the series' length, at that start."""
    if series.all_day:
        first = parse_date(key)
        return all_day(first, first + (parse_date(series.end_date) - parse_date(series.start_date)))
    start_ts = parse_instant(key).timestamp()
    return timed(start_ts, start_ts + series.end_ts - series.start_ts, series.timezone)


def occurrences(series: EventTime, rrule: str, after: date | datetime) -> Iterator[EventTime]:
    """Occurrences from *after* on, in order. The caller stops."""
    for start in _walk(series, rrule, after):
        if series.all_day:
            yield at(series, start.isoformat())
        else:
            yield at(series, datetime.fromtimestamp(start.timestamp(), timezone.utc).isoformat())


def is_occurrence(series: EventTime, rrule: str, key: str) -> bool:
    wanted = at(series, key)
    after = parse_date(key) if series.all_day else parse_instant(key).astimezone(ZoneInfo(series.timezone))
    after -= _MARGIN
    for steps, found in enumerate(occurrences(series, rrule, after)):
        if key_of(found) == key:
            return True
        if found.start_ts > wanted.start_ts + _MARGIN.total_seconds() or steps > MAX_OCCURRENCES:
            break
    return False


def in_range(series: EventTime, rrule: str, span: tuple[float, float, str, str]) -> Iterator[EventTime]:
    """Occurrences that overlap the range of :func:`~tinyagentos.calendar_times.parse_range`."""
    start_ts, end_ts, first_date, after_date = span
    if series.all_day:
        length = parse_date(series.end_date) - parse_date(series.start_date)
        after = parse_date(first_date) - length
    else:
        after = datetime.fromtimestamp(start_ts - (series.end_ts - series.start_ts), ZoneInfo(series.timezone))
    for seen, found in enumerate(occurrences(series, rrule, after - _MARGIN)):
        if seen > MAX_OCCURRENCES + 2:  # the margin's two extra days
            raise TooManyOccurrences()
        if series.all_day:
            if found.start_date >= after_date:
                return
            if found.end_date > first_date:
                yield found
        else:
            if found.start_ts >= end_ts:
                return
            if found.end_ts > start_ts or found.start_ts == found.end_ts >= start_ts:
                yield found


def rekeyed(keys: list[str], old: EventTime, new: EventTime) -> dict[str, str]:
    """The names of *keys* after the series moved from *old* to *new* (same all_day).

    They move by the same number of days and the same clock time, so what was
    left out or changed stays that occurrence.
    """
    if old.all_day:
        step = parse_date(new.start_date) - parse_date(old.start_date)
        return {k: (parse_date(k) + step).isoformat() for k in keys}
    old_zone, new_zone = ZoneInfo(old.timezone), ZoneInfo(new.timezone)
    step = (datetime.fromtimestamp(new.start_ts, new_zone).replace(tzinfo=None)
            - datetime.fromtimestamp(old.start_ts, old_zone).replace(tzinfo=None))
    out = {}
    for key in keys:
        wall = parse_instant(key).astimezone(old_zone).replace(tzinfo=None) + step
        moved = wall.replace(tzinfo=new_zone).timestamp()
        out[key] = datetime.fromtimestamp(moved, timezone.utc).isoformat()
    return out
