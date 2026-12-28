"""Tests for CalendarStore."""
from __future__ import annotations

import asyncio
import sqlite3

import pytest
import pytest_asyncio

from tinyagentos.calendar_events_store import CalendarGone
from tinyagentos.calendar_store import CalendarNotEmpty, CalendarStore
from tinyagentos.calendar_times import changed_time, parse_range, public_times, timed
from tinyagentos.events.bus import EventBus


def _when(start, end):
    return timed(start, end, "UTC")


def _iso(ts):
    return public_times(_when(ts, ts))[0]


def _span(start, end):
    return parse_range(_iso(start), _iso(end))


def _new_times(start=None, end=None):
    return lambda old: changed_time(
        old, is_all_day=None, zone=None,
        start=None if start is None else _iso(start), end=None if end is None else _iso(end))


@pytest_asyncio.fixture
async def store(tmp_path):
    bus = EventBus()
    s = CalendarStore(tmp_path / "calendar.db", event_bus=bus)
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def store_no_bus(tmp_path):
    s = CalendarStore(tmp_path / "calendar.db")
    await s.init()
    yield s
    await s.close()


class TestCalendars:
    @pytest.mark.asyncio
    async def test_create_and_list_calendars(self, store):
        await store.create_calendar(
            user_id="user1", name="Personal", color="#3b82f6", is_default=True
        )
        await store.create_calendar(
            user_id="user1", name="Work", color="#ef4444"
        )

        cals = await store.list_calendars("user1")
        assert len(cals) == 2
        # Default first
        assert cals[0]["name"] == "Personal"
        assert cals[0]["is_default"] is True
        assert cals[1]["name"] == "Work"
        assert cals[1]["is_default"] is False

    @pytest.mark.asyncio
    async def test_user_isolation(self, store):
        await store.create_calendar(user_id="user1", name="User1 Cal")
        await store.create_calendar(user_id="user2", name="User2 Cal")

        u1 = await store.list_calendars("user1")
        u2 = await store.list_calendars("user2")
        assert len(u1) == 1
        assert u1[0]["name"] == "User1 Cal"
        assert len(u2) == 1
        assert u2[0]["name"] == "User2 Cal"

    @pytest.mark.asyncio
    async def test_get_calendar(self, store):
        created = await store.create_calendar(user_id="user1", name="Test")
        fetched = await store.get_calendar(created["id"], "user1")
        assert fetched["id"] == created["id"]
        assert fetched["name"] == "Test"

        # Not found for other user
        assert await store.get_calendar(created["id"], "user2") is None

    @pytest.mark.asyncio
    async def test_update_calendar(self, store):
        cal = await store.create_calendar(user_id="user1", name="Old", color="#111")
        updated = await store.update_calendar(cal["id"], "user1", name="New", color="#222")
        assert updated["name"] == "New"
        assert updated["color"] == "#222"

    @pytest.mark.asyncio
    async def test_update_calendar_default_transfer(self, store):
        cal1 = await store.create_calendar(user_id="user1", name="Cal1", is_default=True)
        cal2 = await store.create_calendar(user_id="user1", name="Cal2", is_default=False)

        await store.update_calendar(cal2["id"], "user1", is_default=True)

        cals = await store.list_calendars("user1")
        assert cals[0]["id"] == cal2["id"]
        assert cals[0]["is_default"] is True
        assert cals[1]["id"] == cal1["id"]
        assert cals[1]["is_default"] is False

    @pytest.mark.asyncio
    async def test_delete_calendar(self, store):
        cal = await store.create_calendar(user_id="user1", name="ToDelete")
        deleted = await store.delete_calendar(cal["id"], "user1")
        assert deleted["deleted"] is True
        assert await store.get_calendar(cal["id"], "user1") is None

        # Not found for other user
        cal2 = await store.create_calendar(user_id="user2", name="Other")
        deleted = await store.delete_calendar(cal2["id"], "user1")
        assert deleted is None


class TestEvents:
    @pytest.mark.asyncio
    async def test_create_and_list_events(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0  # 2024-01-01 00:00:00 UTC
        end = start + 3600

        evt = await store.create_event(
            user_id="user1",
            calendar_id=cal["id"],
            title="Meeting",
            when=_when(start, end),
            location="Room A",
            notes="Discussion",
            attendees=[{"name": "Alice", "email": "alice@example.com", "status": "accepted"}],
        )

        events = await store.list_events("user1", span=_span(start - 100, end + 100))
        assert len(events) == 1
        e = events[0]
        assert e["id"] == evt["id"]
        assert e["title"] == "Meeting"
        assert e["start"] == _iso(start)
        assert e["end"] == _iso(end)
        assert e["location"] == "Room A"
        assert e["notes"] == "Discussion"
        assert len(e["attendees"]) == 1
        assert e["attendees"][0]["name"] == "Alice"
        assert e["attendees"][0]["status"] == "accepted"

    @pytest.mark.asyncio
    async def test_event_user_isolation(self, store):
        cal1 = await store.create_calendar(user_id="user1", name="Cal1")
        cal2 = await store.create_calendar(user_id="user2", name="Cal2")
        start = 1704067200.0
        end = start + 3600

        await store.create_event(user_id="user1", calendar_id=cal1["id"], title="E1", when=_when(start, end))
        await store.create_event(user_id="user2", calendar_id=cal2["id"], title="E2", when=_when(start, end))

        u1 = await store.list_events("user1", span=_span(start - 100, end + 100))
        u2 = await store.list_events("user2", span=_span(start - 100, end + 100))
        assert len(u1) == 1
        assert u1[0]["title"] == "E1"
        assert len(u2) == 1
        assert u2[0]["title"] == "E2"

    @pytest.mark.asyncio
    async def test_event_calendar_filter(self, store):
        cal1 = await store.create_calendar(user_id="user1", name="Cal1")
        cal2 = await store.create_calendar(user_id="user1", name="Cal2")
        start = 1704067200.0
        end = start + 3600

        await store.create_event(user_id="user1", calendar_id=cal1["id"], title="E1", when=_when(start, end))
        await store.create_event(user_id="user1", calendar_id=cal2["id"], title="E2", when=_when(start, end))

        all_events = await store.list_events("user1", span=_span(start - 100, end + 100))
        cal1_events = await store.list_events("user1", span=_span(start - 100, end + 100), calendar_id=cal1["id"])
        cal2_events = await store.list_events("user1", span=_span(start - 100, end + 100), calendar_id=cal2["id"])

        assert len(all_events) == 2
        assert len(cal1_events) == 1
        assert cal1_events[0]["title"] == "E1"
        assert len(cal2_events) == 1
        assert cal2_events[0]["title"] == "E2"

    @pytest.mark.asyncio
    async def test_event_time_range_query(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        day1 = 1704067200.0  # Jan 1
        day2 = 1704153600.0  # Jan 2
        day3 = 1704240000.0  # Jan 3

        await store.create_event(user_id="user1", calendar_id=cal["id"], title="Day1", when=_when(day1, day1 + 3600))
        await store.create_event(user_id="user1", calendar_id=cal["id"], title="Day2", when=_when(day2, day2 + 3600))
        await store.create_event(user_id="user1", calendar_id=cal["id"], title="Day3", when=_when(day3, day3 + 3600))

        # Query day2 only
        events = await store.list_events("user1", span=_span(day2 - 1, day2 + 1))
        assert len(events) == 1
        assert events[0]["title"] == "Day2"

        # Query day1-day2
        events = await store.list_events("user1", span=_span(day1 - 1, day2 + 1))
        assert len(events) == 2
        titles = [e["title"] for e in events]
        assert "Day1" in titles
        assert "Day2" in titles

    @pytest.mark.asyncio
    async def test_get_event(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0
        end = start + 3600

        created = await store.create_event(user_id="user1", calendar_id=cal["id"], title="Test", when=_when(start, end))
        fetched = await store.get_event(created["id"], "user1")
        assert fetched["id"] == created["id"]
        assert fetched["title"] == "Test"

    @pytest.mark.asyncio
    async def test_update_event(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0
        end = start + 3600

        created = await store.create_event(user_id="user1", calendar_id=cal["id"], title="Old", when=_when(start, end))
        updated = await store.update_event(created["id"], "user1", title="New", location="Room B")
        assert updated["title"] == "New"
        assert updated["location"] == "Room B"
        assert updated["start"] == _iso(start)  # unchanged

    @pytest.mark.asyncio
    async def test_move_event(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0
        end = start + 3600

        created = await store.create_event(user_id="user1", calendar_id=cal["id"], title="Test", when=_when(start, end))
        new_start = start + 86400
        new_end = end + 86400
        moved = await store.update_event(created["id"], "user1", retime=_new_times(new_start, new_end))
        assert moved["start"] == _iso(new_start)
        assert moved["end"] == _iso(new_end)

    @pytest.mark.asyncio
    async def test_shift_event(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0
        end = start + 3600

        created = await store.create_event(user_id="user1", calendar_id=cal["id"], title="Test", when=_when(start, end))
        shifted = await store.shift_event(created["id"], "user1", days=7)
        assert shifted["start"] == _iso(start + 7 * 86400)
        assert shifted["end"] == _iso(end + 7 * 86400)

    @pytest.mark.asyncio
    async def test_soft_delete_event(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0
        end = start + 3600

        created = await store.create_event(user_id="user1", calendar_id=cal["id"], title="Test", when=_when(start, end))
        deleted = await store.delete_event(created["id"], "user1")
        assert deleted["deleted"] is True
        assert deleted["deleted_at"] is not None

        # Not in normal list
        events = await store.list_events("user1", span=_span(start - 100, end + 100))
        assert len(events) == 0

        # But in include_deleted
        events = await store.list_events("user1", span=_span(start - 100, end + 100), include_deleted=True)
        assert len(events) == 1
        assert events[0]["deleted"] is True

    @pytest.mark.asyncio
    async def test_restore_event(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0
        end = start + 3600

        created = await store.create_event(user_id="user1", calendar_id=cal["id"], title="Test", when=_when(start, end))
        await store.delete_event(created["id"], "user1")
        restored = await store.restore_event(created["id"], "user1")
        assert restored["deleted"] is False
        assert restored["deleted_at"] is None

        events = await store.list_events("user1", span=_span(start - 100, end + 100))
        assert len(events) == 1


class TestSSEEvents:
    @pytest.mark.asyncio
    async def test_event_emitted_on_create(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0
        end = start + 3600

        # Subscribe to user channel AFTER calendar creation
        q = await store._event_bus.subscribe("user:user1")
        # Drain replay buffer
        while not q.empty():
            q.get_nowait()

        await store.create_event(
            user_id="user1", calendar_id=cal["id"], title="Test", when=_when(start, end)
        )

        ev = await q.get()
        assert ev.kind == "calendar.event_created"
        assert ev.payload["entity_type"] == "events"

    @pytest.mark.asyncio
    async def test_event_emitted_on_update(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0
        end = start + 3600

        created = await store.create_event(user_id="user1", calendar_id=cal["id"], title="Old", when=_when(start, end))

        # Subscribe AFTER event creation, so we only see the update
        q = await store._event_bus.subscribe("user:user1")
        # Drain replay buffer
        while not q.empty():
            q.get_nowait()

        await store.update_event(created["id"], "user1", title="New")

        ev = await q.get()
        assert ev.kind == "calendar.event_updated"
        assert ev.payload["entity_type"] == "events"

    @pytest.mark.asyncio
    async def test_event_emitted_on_delete(self, store):
        cal = await store.create_calendar(user_id="user1", name="Cal")
        start = 1704067200.0
        end = start + 3600

        created = await store.create_event(user_id="user1", calendar_id=cal["id"], title="Test", when=_when(start, end))

        # Subscribe AFTER event creation
        q = await store._event_bus.subscribe("user:user1")
        # Drain replay buffer
        while not q.empty():
            q.get_nowait()

        await store.delete_event(created["id"], "user1")

        ev = await q.get()
        assert ev.kind == "calendar.event_deleted"
        assert ev.payload["entity_type"] == "events"
        assert ev.payload["id"] == created["id"]

    @pytest.mark.asyncio
    async def test_calendar_events_emitted(self, store):
        q = await store._event_bus.subscribe("user:user1")

        await store.create_calendar(user_id="user1", name="NewCal")

        ev = await q.get()
        assert ev.kind == "calendar.event_created"
        assert ev.payload["entity_type"] == "calendars"

    @pytest.mark.asyncio
    async def test_no_bus_no_crash(self, store_no_bus):
        # Should not crash when event_bus is None
        cal = await store_no_bus.create_calendar(user_id="user1", name="NoBus")
        assert cal["name"] == "NoBus"


async def _event(store, start=1000.0, end=2000.0, cal=None):
    cal = cal or await store.create_calendar(user_id="user1", name="C")
    return await store.create_event(
        user_id="user1", calendar_id=cal["id"], title="Secret title", when=_when(start, end)
    )


@pytest.mark.asyncio
async def test_two_defaults_at_once_leave_one(store):
    await asyncio.gather(
        *(store.create_calendar(user_id="user1", name=f"C{i}", is_default=True) for i in range(8))
    )
    assert sum(c["is_default"] for c in await store.list_calendars("user1")) == 1


@pytest.mark.asyncio
async def test_a_failed_change_keeps_the_old_default(store):
    cal = await store.create_calendar(user_id="user1", name="Main", is_default=True)
    with pytest.raises(sqlite3.Error):
        await store.create_calendar(user_id="user1", name=None, is_default=True)
    await store.create_calendar(user_id="user2", name="Other")
    assert (await store.get_calendar(cal["id"], "user1"))["is_default"] is True


@pytest.mark.asyncio
async def test_two_shifts_at_once_both_count(store):
    evt = await _event(store)
    await asyncio.gather(*(store.shift_event(evt["id"], "user1", 7) for _ in range(2)))
    after = await store.get_event(evt["id"], "user1")
    assert (after["start"], after["end"]) == (_iso(1000.0 + 14 * 86400), _iso(2000.0 + 14 * 86400))


@pytest.mark.asyncio
async def test_a_start_after_the_stored_end_is_refused(store):
    evt = await _event(store)
    with pytest.raises(ValueError, match="start must be before"):
        await store.update_event(evt["id"], "user1", retime=_new_times(start=3000.0))
    assert (await store.get_event(evt["id"], "user1"))["start"] == _iso(1000.0)
    assert (await store.update_event(evt["id"], "user1", retime=_new_times(end=2500.0)))["end"] == _iso(2500.0)


@pytest.mark.asyncio
async def test_a_calendar_with_events_is_not_deleted(store):
    evt = await _event(store)
    with pytest.raises(CalendarNotEmpty):
        await store.delete_calendar(evt["calendar_id"], "user1")
    await store.delete_event(evt["id"], "user1")
    assert (await store.delete_calendar(evt["calendar_id"], "user1"))["deleted"] is True
    with pytest.raises(CalendarGone):
        await store.restore_event(evt["id"], "user1")


@pytest.mark.asyncio
async def test_the_stream_says_what_changed_but_not_what_it_contains(store):
    q = await store._event_bus.subscribe("user:user1")
    evt = await _event(store)
    await store.update_event(evt["id"], "user1", title="Other title")
    await store.delete_event(evt["id"], "user1")
    seen = [q.get_nowait() for _ in range(q.qsize())]
    assert len(seen) == 4
    assert all(set(e.payload) == {"entity_type", "id"} for e in seen)
