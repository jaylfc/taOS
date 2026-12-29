"""Calendar edges: preconditions, one changed occurrence of a series, and moves at the borders."""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from tinyagentos.calendar_http import if_match
from tinyagentos.calendar_recurrence import MAX_OCCURRENCES, TooManyOccurrences, in_range
from tinyagentos.calendar_store import CalendarStore, PreconditionFailed
from tinyagentos.calendar_times import make_time, parse_range, public_times, shifted
from tinyagentos.events.bus import SystemEvent
from tinyagentos.routes.os_events import _relay

ME = "u1"


@pytest_asyncio.fixture
async def store(tmp_path):
    s = CalendarStore(tmp_path / "calendar.db")
    await s.init()
    yield s
    await s.close()


def _day(day: str, after: str):
    return make_time(is_all_day=True, start=day, end=after, zone=None)


async def _series(store, day="2027-03-01", after="2027-03-02", rrule="FREQ=DAILY;COUNT=5"):
    cal = await store.create_calendar(user_id=ME, name="C")
    return await store.create_event(
        user_id=ME, calendar_id=cal["id"], title="T", when=_day(day, after), rrule=rrule)


@pytest.mark.parametrize("header,tags", [
    (None, None),
    ("*", None),
    (' "a" , "b"', ("a", "b")),
    ('"a,*,b"', ("a,*,b",)),
    ('"*"', ("*",)),
    ('W/"a"', ()),
    ('W/"a", "b"', ("b",)),
    ("a", ()),
])
def test_if_match_takes_whole_strong_tags_only(header, tags):
    assert if_match(header) == tags


@pytest.mark.asyncio
async def test_a_tag_that_is_a_star_is_not_the_wildcard(store):
    event = await _series(store)
    with pytest.raises(PreconditionFailed):
        await store.update_event(event["id"], ME, title="new", if_match=("*",))


@pytest.mark.asyncio
async def test_changing_an_occurrence_by_its_own_id_changes_the_series_etag(store):
    series = await _series(store)
    one = await store.change_occurrence(series["id"], ME, "2027-03-02", title="one")
    before = await store.get_event(series["id"], ME)

    await store.update_event(one["id"], ME, title="two", if_match=(one["etag"],))
    after = await store.get_event(series["id"], ME)
    assert after["etag"] != before["etag"] and after["version"] > before["version"]
    with pytest.raises(PreconditionFailed):
        await store.update_event(series["id"], ME, title="late", if_match=(before["etag"],))


@pytest.mark.asyncio
async def test_a_patch_that_changes_nothing_leaves_the_series_alone(store):
    series = await _series(store)
    one = await store.change_occurrence(series["id"], ME, "2027-03-02", title="one")
    before = await store.get_event(series["id"], ME)
    await store.update_event(one["id"], ME)
    assert await store.get_event(series["id"], ME) == before


@pytest.mark.asyncio
async def test_deleting_an_occurrence_by_id_hits_it_after_the_series_moved(store, monkeypatch):
    """The series moves a day between reading the occurrence and deleting it."""
    series = await _series(store)
    second = await store.change_occurrence(series["id"], ME, "2027-03-02", title="second")
    third = await store.change_occurrence(series["id"], ME, "2027-03-03", title="third")
    read = store.get_event

    async def then_moved(event_id, user_id, *args, **kwargs):
        event = await read(event_id, user_id, *args, **kwargs)
        monkeypatch.setattr(store, "get_event", read)
        await store.shift_event(series["id"], ME, 1)
        return event

    monkeypatch.setattr(store, "get_event", then_moved)
    await store.delete_event(third["id"], ME)
    assert await read(third["id"], ME) is None
    assert (await read(second["id"], ME))["title"] == "second"


@pytest.mark.asyncio
async def test_changed_occurrences_count_toward_the_limit(store):
    await _series(store, "2020-01-01", "2020-01-02", f"FREQ=DAILY;COUNT={MAX_OCCURRENCES}")
    other = await _series(store, "2020-01-01", "2020-01-02", "FREQ=DAILY;COUNT=1")
    span = parse_range("2019-12-31T00:00:00Z", "2026-01-01T00:00:00Z")
    await store.change_occurrence(other["id"], ME, "2020-01-01", title="one")
    with pytest.raises(TooManyOccurrences):
        await store.list_events(ME, span=span)
    await store.delete_occurrence(other["id"], ME, "2020-01-01")
    assert len(await store.list_events(ME, span=span)) == MAX_OCCURRENCES


def test_a_day_move_out_of_the_first_year_is_refused():
    with pytest.raises(ValueError):
        shifted(_day("1900-01-01", "1900-01-02"), -1)


def test_a_move_by_no_days_keeps_the_second_of_a_repeated_hour():
    # London, 31 October 2027: 01:30 comes twice; +00:00 is the second one.
    old = make_time(is_all_day=False, start="2027-10-31T01:30:00+00:00",
                    end="2027-10-31T02:30:00+00:00", zone="Europe/London")
    assert shifted(old, 0) == old
    assert public_times(old)[0] == "2027-10-31T01:30:00+00:00"


@pytest.mark.asyncio
async def test_calendar_events_an_agent_may_not_see_take_no_slot():
    src, dst, lag = asyncio.Queue(), asyncio.Queue(maxsize=1), {"dropped": 0}
    for source in ("agents", "calendar", "calendar"):
        src.put_nowait(SystemEvent(kind=source, source=source, targets=[], payload={}))
    task = asyncio.create_task(_relay(src, dst, lag, hidden_source="calendar"))
    try:
        async with asyncio.timeout(3):
            while not src.empty():
                await asyncio.sleep(0.01)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert dst.get_nowait().kind == "agents" and lag["dropped"] == 0


def _in(rule: str, first: str, last: str, *, start="2020-01-01", end="2020-01-02") -> list[str]:
    span = parse_range(f"{first}T00:00:00Z", f"{last}T00:00:00Z")
    return [o.start_date for o in in_range(_day(start, end), rule, span)]


@pytest.mark.timeout(20)
@pytest.mark.parametrize("rule,first,last,count", [
    ("FREQ=DAILY", "2025-01-01", "2026-01-01", 365),
    ("FREQ=DAILY;COUNT=100", "2019-12-31", "2030-01-01", 100),  # ended long before the range does
    ("FREQ=DAILY;UNTIL=20200110", "2025-01-01", "2025-02-01", 0),
    ("FREQ=DAILY", "1901-01-01", "2020-02-01", 31),  # the range begins long before the series
    ("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "2020-01-01", "2021-01-01", 262),
    ("FREQ=YEARLY;INTERVAL=30", "2020-01-01", "2090-01-01", 3),
    ("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29", "2020-01-02", "2033-01-01", 4),
])
def test_a_long_or_ended_repeat_is_worked_out_in_seconds(rule, first, last, count):
    days = _in(rule, first, last)
    assert len(days) == count and days == sorted(set(days))


def test_an_occurrence_that_began_before_the_range_is_there_once():
    # ten days long, every 40 days: some lie across the borders of the windows searched
    days = _in("FREQ=DAILY;INTERVAL=40", "2020-02-15", "2021-02-01", end="2020-01-11")
    assert days[0] == "2020-02-10" and len(days) == len(set(days)) == 9
