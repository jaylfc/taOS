"""The calendar API as its clients will use it: accounts, times, versions, delete."""
from __future__ import annotations

import asyncio
import json
import sqlite3
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.calendar_store import CalendarStore
from tinyagentos.events.bus import EventBus, SystemEvent

EVENTS = "/api/calendar/events"
CALS = "/api/calendar/calendars"


@pytest_asyncio.fixture
async def client(client, app):
    app.state.calendar_store = CalendarStore(app.state.data_dir / "calendar.db")
    await app.state.calendar_store.init()
    yield client
    await app.state.calendar_store.close()


async def _calendar(client, **extra):
    resp = await client.post(CALS, json={"name": "C", **extra})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _event(client, start="2026-12-22T09:00:00+00:00", end="2026-12-22T10:00:00+00:00", **extra):
    body = {"title": "T", "start": start, "end": end, "tzid": "Europe/London", **extra}
    if body.get("all_day"):
        body.pop("tzid")
    if "calendar_id" not in body:
        body["calendar_id"] = (await _calendar(client))["id"]
    resp = await client.post(EVENTS, json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _titles(client, start, end):
    resp = await client.get(EVENTS, params={"start": start, "end": end})
    assert resp.status_code == 200, resp.text
    return sorted(e["title"] for e in resp.json())


def _second_person(app):
    code = app.state.auth.add_user_invite("user2", "admin")
    app.state.auth.complete_invite("user2", code, "user2", "", "testpass1")
    token = app.state.auth.create_session(user_id=app.state.auth.find_user("user2")["id"], long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        cookies={"taos_session": token}, event_hooks=csrf_event_hooks(),
    )


# ------------------------------------------------------------------- accounts


@pytest.mark.asyncio
async def test_another_person_gets_404_on_every_route_even_an_admin(client, app):
    async with _second_person(app) as other:
        theirs = await _event(other)
        mine = await _event(client)
        event = f"{EVENTS}/{theirs['id']}"
        calendar = f"{CALS}/{theirs['calendar_id']}"
        for method, path, body in (
            ("GET", event, None),
            ("GET", event + "?include_deleted=true", None),
            ("PATCH", event, {"title": "mine now"}),
            ("POST", event + "/move", {"shift_days": 7}),
            ("DELETE", event, None),
            ("POST", event + "/restore", None),
            ("GET", calendar, None),
            ("PATCH", calendar, {"name": "mine now"}),
            ("DELETE", calendar, None),
            ("POST", calendar + "/restore", None),
            ("PATCH", f"{EVENTS}/{mine['id']}", {"calendar_id": theirs["calendar_id"]}),
            ("POST", EVENTS, {"title": "x", "start": "2026-12-22T09:00:00Z", "end": "2026-12-22T10:00:00Z",
                              "tzid": "UTC", "calendar_id": theirs["calendar_id"]}),
        ):
            resp = await client.request(method, path, json=body)
            assert resp.status_code == 404, f"{method} {path}: {resp.status_code} {resp.text}"
        unchanged = (await other.get(event)).json()
        assert (unchanged["title"], unchanged["version"]) == ("T", 1)
        resp = await client.get(EVENTS, params={"start": "2026-01-01T00:00:00Z", "end": "2028-01-01T00:00:00Z",
                                                "calendar_id": theirs["calendar_id"]})
        assert resp.json() == []


@pytest.mark.asyncio
async def test_an_account_id_in_a_request_is_refused(client):
    cal = await _calendar(client)
    resp = await client.post(CALS, json={"name": "C", "user_id": "someone"})
    assert resp.status_code == 422, resp.text
    resp = await client.patch(f"{CALS}/{cal['id']}", json={"user_id": "someone"})
    assert resp.status_code == 422, resp.text


class _Listening:
    """Just enough of a request for the real /api/events/stream handler."""

    def __init__(self, bus, **state):
        self.state = SimpleNamespace(**state)
        self.app = SimpleNamespace(state=SimpleNamespace(event_bus=bus))

    async def is_disconnected(self):
        return False


async def _first_frame(**state):
    from tinyagentos.routes.event_stream import events_stream

    bus = EventBus()
    for kind, source in (("calendar.event_created", "calendar"), ("other.thing", "test")):
        await bus.publish_to("user:u1", SystemEvent(kind=kind, source=source, targets=["user:u1"], payload={}))
    frames = (await events_stream(_Listening(bus, user_id="u1", **state))).body_iterator
    try:
        frame = await asyncio.wait_for(frames.__anext__(), 5)
    finally:
        await frames.aclose()
    return json.loads(frame.split("data: ", 1)[1])["type"]


@pytest.mark.asyncio
async def test_the_stream_gives_calendar_events_to_a_person_and_not_to_an_agent():
    assert await _first_frame(via="session") == "calendar.event_created"
    assert await _first_frame(via="agent_token", agent_name="helper") == "other.thing"
    assert await _first_frame(via="registry_jwt_deployed_agent", agent_name="helper") == "other.thing"


# ---------------------------------------------------------------------- times


@pytest.mark.asyncio
async def test_a_timed_event_is_stored_in_utc_and_keeps_its_zone(client, app):
    evt = await _event(client, "2026-07-01T09:00:00+01:00", "2026-07-01T10:00:00+01:00")
    assert evt["tzid"] == "Europe/London"
    assert evt["start"] == "2026-07-01T09:00:00+01:00"
    utc = await _event(client, "2026-07-01T08:00:00Z", "2026-07-01T09:00:00Z")
    assert utc["start"] == "2026-07-01T09:00:00+01:00"
    with sqlite3.connect(app.state.data_dir / "calendar.db") as db:
        stored = db.execute("SELECT start_ts FROM events WHERE id = ?", (evt["id"],)).fetchone()[0]
    assert stored == 1782892800.0  # 08:00 UTC


@pytest.mark.asyncio
async def test_a_timed_event_needs_a_real_time_zone(client):
    cal = (await _calendar(client))["id"]
    body = {"title": "T", "calendar_id": cal, "start": "2026-07-01T09:00:00Z", "end": "2026-07-01T10:00:00Z"}
    for zone in (None, "Mars/Olympus", "Europe", "../etc/passwd", "+01:00"):
        resp = await client.post(EVENTS, json={**body, **({"tzid": zone} if zone else {})})
        assert resp.status_code == 400, f"{zone}: {resp.status_code} {resp.text}"


@pytest.mark.asyncio
async def test_an_all_day_event_is_a_date_and_not_an_instant(client):
    evt = await _event(client, "2026-12-25", "2026-12-26", all_day=True)
    assert (evt["start"], evt["end"], evt["tzid"]) == ("2026-12-25", "2026-12-26", "")
    cal = evt["calendar_id"]
    for start, end in (
        ("2026-12-25T00:00:00Z", "2026-12-25T10:00:00Z"),
        ("2026-12-25", "2026-12-25"),
        ("2026-12-25T09:00:00Z", "2026-12-26"),
    ):
        body = {"title": "x", "calendar_id": cal, "all_day": True, "start": start, "end": end}
        resp = await client.post(EVENTS, json=body)
        assert resp.status_code == 400, f"{start} {end}: {resp.status_code} {resp.text}"
    # On the 25th wherever the person is, and on neither neighbouring day.
    for offset in ("+14:00", "-12:00", "+00:00"):
        day = lambda d: f"2026-12-{d}T00:00:00{offset}"
        assert await _titles(client, day(25), day(26)) == ["T"], offset
        assert await _titles(client, day(24), day(25)) == [], offset
        assert await _titles(client, day(26), day(27)) == [], offset


@pytest.mark.asyncio
async def test_a_range_gives_every_event_that_overlaps_it_and_no_neighbour(client):
    day = "2026-07-02T{}:00+01:00"
    await _event(client, "2026-07-01T23:00:00+01:00", day.format("00:00"), title="ends at midnight")
    await _event(client, "2026-07-01T23:00:00+01:00", day.format("00:30"), title="runs over midnight")
    await _event(client, "2026-06-01T00:00:00+01:00", "2026-08-01T00:00:00+01:00", title="covers it all")
    await _event(client, day.format("00:00"), day.format("00:00"), title="a moment at the start")
    await _event(client, "2026-07-03T00:00:00+01:00", "2026-07-03T01:00:00+01:00", title="next day")
    assert await _titles(client, day.format("00:00"), "2026-07-03T00:00:00+01:00") == [
        "a moment at the start", "covers it all", "runs over midnight",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("before,after", [
    ("2027-03-25T09:00:00+00:00", "2027-04-01T09:00:00+01:00"),  # spring forward
    ("2027-10-28T09:00:00+01:00", "2027-11-04T09:00:00+00:00"),  # fall back
])
async def test_moving_a_week_across_a_clock_change_keeps_the_local_time(client, before, after):
    evt = await _event(client, before, before.replace("T09:", "T10:"))
    resp = await client.post(f"{EVENTS}/{evt['id']}/move", json={"shift_days": 7})
    assert resp.status_code == 200, resp.text
    assert (resp.json()["start"], resp.json()["end"]) == (after, after.replace("T09:", "T10:"))


@pytest.mark.asyncio
async def test_a_move_into_the_missing_hour_never_ends_before_it_starts(client):
    evt = await _event(client, "2027-03-21T01:30:00+00:00", "2027-03-21T02:00:00+00:00")
    moved = (await client.post(f"{EVENTS}/{evt['id']}/move", json={"shift_days": 7})).json()
    assert (moved["start"], moved["end"]) == ("2027-03-28T02:30:00+01:00", "2027-03-28T03:00:00+01:00")


@pytest.mark.asyncio
async def test_an_all_day_event_moves_by_dates(client):
    evt = await _event(client, "2027-03-27", "2027-03-29", all_day=True)
    moved = (await client.post(f"{EVENTS}/{evt['id']}/move", json={"shift_days": 7})).json()
    assert (moved["start"], moved["end"]) == ("2027-04-03", "2027-04-05")


@pytest.mark.asyncio
async def test_switching_to_all_day_and_back_needs_the_whole_new_time(client):
    evt = await _event(client)
    url = f"{EVENTS}/{evt['id']}"
    assert (await client.patch(url, json={"all_day": True})).status_code == 400
    resp = await client.patch(url, json={"all_day": True, "start": "2026-12-22", "end": "2026-12-23"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["tzid"] == ""
    assert (await client.patch(url, json={"all_day": False})).status_code == 400
    resp = await client.patch(url, json={"all_day": False, "start": "2026-12-22T09:00:00Z",
                                         "end": "2026-12-22T10:00:00Z", "tzid": "Asia/Tokyo"})
    assert resp.json()["start"] == "2026-12-22T18:00:00+09:00", resp.text


@pytest.mark.asyncio
async def test_a_move_takes_days_or_times_but_not_both(client):
    evt = await _event(client)
    body = {"shift_days": 1, "start": "2026-12-23T09:00:00Z", "end": "2026-12-23T10:00:00Z"}
    resp = await client.post(f"{EVENTS}/{evt['id']}/move", json=body)
    assert resp.status_code == 400, resp.text
    resp = await client.post(f"{EVENTS}/{evt['id']}/move", json={"shift_days": 10**9})
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_a_time_far_outside_the_calendar_is_refused_not_a_crash(client):
    cal = (await _calendar(client))["id"]
    body = {"title": "T", "calendar_id": cal, "tzid": "UTC",
            "start": "0001-01-01T00:00:00+14:00", "end": "9999-12-31T23:00:00-12:00"}
    assert (await client.post(EVENTS, json=body)).status_code == 400


# ------------------------------------------------------------------- versions


@pytest.mark.asyncio
async def test_uid_stays_and_version_counts_and_an_old_version_is_refused(client):
    evt = await _event(client)
    assert evt["ical_uid"] and evt["version"] == 1
    url = f"{EVENTS}/{evt['id']}"
    second = (await client.patch(url, json={"title": "two", "version": 1})).json()
    assert (second["version"], second["ical_uid"]) == (2, evt["ical_uid"])
    for method, path, body in (
        ("PATCH", url, {"title": "stale", "version": 1}),
        ("POST", url + "/move", {"shift_days": 1, "version": 1}),
        ("DELETE", url + "?version=1", None),
    ):
        resp = await client.request(method, path, json=body)
        assert resp.status_code == 409, f"{method} {path}: {resp.status_code} {resp.text}"
        assert resp.json()["current"]["version"] == 2
    assert (await client.get(url)).json()["title"] == "two"
    assert (await client.delete(url + "?version=2")).status_code == 200
    assert (await client.post(url + "/restore?version=2")).status_code == 409
    restored = (await client.post(url + "/restore?version=3")).json()["event"]
    assert (restored["version"], restored["ical_uid"]) == (4, evt["ical_uid"])


@pytest.mark.asyncio
async def test_two_writers_with_the_same_version_do_not_both_win(client):
    evt = await _event(client)
    answers = await asyncio.gather(*(
        client.patch(f"{EVENTS}/{evt['id']}", json={"title": t, "version": 1}) for t in "ab"
    ))
    assert sorted(a.status_code for a in answers) == [200, 409]


@pytest.mark.asyncio
async def test_a_calendar_has_a_version_too(client):
    cal = await _calendar(client)
    url = f"{CALS}/{cal['id']}"
    assert (await client.patch(url, json={"name": "B", "version": cal["version"]})).json()["version"] == 2
    assert (await client.patch(url, json={"name": "C", "version": 1})).status_code == 409
    assert (await client.delete(url + "?version=1")).status_code == 409


# --------------------------------------------------------------------- delete


@pytest.mark.asyncio
async def test_a_deleted_calendar_is_kept_and_can_be_brought_back(client, app):
    evt = await _event(client)
    cal = f"{CALS}/{evt['calendar_id']}"
    await client.delete(f"{EVENTS}/{evt['id']}")
    assert (await client.delete(cal)).status_code == 200
    assert (await client.get(cal)).status_code == 404
    assert (await client.get(CALS)).json() == []
    assert [c["deleted"] for c in (await client.get(CALS + "?include_deleted=true")).json()] == [True]
    assert (await client.post(f"{EVENTS}/{evt['id']}/restore")).status_code == 409
    assert (await client.post(cal + "/restore")).status_code == 200
    resp = await client.post(f"{EVENTS}/{evt['id']}/restore")
    assert resp.status_code == 200, resp.text
    assert resp.json()["event"]["calendar_id"] == evt["calendar_id"]


@pytest.mark.asyncio
async def test_an_event_can_change_to_another_of_my_calendars(client):
    evt = await _event(client)
    other = await _calendar(client)
    resp = await client.patch(f"{EVENTS}/{evt['id']}", json={"calendar_id": other["id"]})
    assert resp.status_code == 200, resp.text
    assert resp.json()["calendar_id"] == other["id"]


# --------------------------------------------------------------------- limits


@pytest.mark.asyncio
async def test_text_and_attendees_have_limits(client):
    evt = await _event(client)
    url = f"{EVENTS}/{evt['id']}"
    person = {"name": "A", "email": "a@example.com"}
    for body in (
        {"title": "x" * 501}, {"location": "x" * 501}, {"notes": "x" * 20001},
        {"attendees": [person] * 201}, {"attendees": [{**person, "name": "x" * 201}]},
        {"attendees": [{**person, "email": "x" * 321}]}, {"attendees": [{**person, "status": "maybe"}]},
        {"attendees": [{**person, "extra": "x" * 9999}]},
    ):
        resp = await client.patch(url, json=body)
        assert resp.status_code == 422, f"{list(body)}: {resp.status_code}"
    assert (await client.post(CALS, json={"name": "x" * 201})).status_code == 422
    assert (await client.post(CALS, json={"name": "C", "description": "x" * 2001})).status_code == 422


@pytest.mark.asyncio
async def test_a_reader_does_not_see_a_change_that_is_not_committed(tmp_path):
    store = CalendarStore(tmp_path / "calendar.db")
    await store.init()
    try:
        await store.create_calendar(user_id="u", name="Main", is_default=True)
        clear, cleared, go = store._clear_default, asyncio.Event(), asyncio.Event()

        async def slow(user_id):
            await clear(user_id)
            cleared.set()
            await go.wait()

        store._clear_default = slow
        writing = asyncio.create_task(store.create_calendar(user_id="u", name="New", is_default=True))
        await cleared.wait()
        reading = asyncio.create_task(store.list_calendars("u"))
        await asyncio.sleep(0.05)
        go.set()
        await writing
        assert sum(c["is_default"] for c in await reading) == 1
    finally:
        await store.close()


# -------------------------------------------------------------------- upgrade

# The tables exactly as the first version of the calendar (55cfbdde) made them.
FIRST_SCHEMA = """
CREATE TABLE calendars (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL DEFAULT '', name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#3b82f6', description TEXT NOT NULL DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE events (
    id TEXT PRIMARY KEY, calendar_id TEXT NOT NULL, user_id TEXT NOT NULL DEFAULT '', title TEXT NOT NULL,
    start_ts REAL NOT NULL, end_ts REAL NOT NULL, all_day INTEGER NOT NULL DEFAULT 0,
    location TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
    attendees_json TEXT NOT NULL DEFAULT '[]', deleted INTEGER NOT NULL DEFAULT 0, deleted_at REAL,
    created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
INSERT INTO calendars VALUES ('cal-old', 'u', 'Old', '#fff', '', 1, 1, 1);
INSERT INTO events VALUES ('evt-timed','cal-old','u','Timed',1782892800,1782896400,0,'','','[]',0,NULL,1,1);
INSERT INTO events VALUES ('evt-day','cal-old','u','Day',1798153200,1798239599,1,'','','[]',0,NULL,1,1);
"""  # evt-day: 2026-12-25 00:00 to 23:59:59 at +01:00


@pytest.mark.asyncio
async def test_the_real_start_upgrades_the_first_tables(app):
    path = app.state.data_dir / "calendar.db"
    with sqlite3.connect(path) as db:
        db.executescript(FIRST_SCHEMA)
    async with app.router.lifespan_context(app):
        store = app.state.calendar_store
        assert [(c["name"], c["version"], c["deleted"]) for c in await store.list_calendars("u")] == [("Old", 1, False)]
        timed = await store.get_event("evt-timed", "u")
        assert (timed["start"], timed["tzid"], timed["version"], timed["ical_uid"]) == (
            "2026-07-01T08:00:00+00:00", "UTC", 1, "evt-timed")
        day = await store.get_event("evt-day", "u")
        assert (day["start"], day["end"], day["tzid"]) == ("2026-12-25", "2026-12-26", "")
    again = CalendarStore(path)
    await again.init()
    assert (await again.get_event("evt-day", "u"))["start"] == "2026-12-25"
    await again.close()


@pytest.mark.asyncio
async def test_the_real_start_makes_the_database_in_a_folder_without_one(app):
    path = app.state.data_dir / "calendar.db"
    assert not path.exists()
    async with app.router.lifespan_context(app):
        assert await app.state.calendar_store.list_calendars("u") == []
    assert path.exists()
    assert app.state.calendar_store._db is None  # the shutdown closed it


@pytest.mark.asyncio
async def test_the_os_event_stream_does_not_tell_an_agent_about_the_calendar_either():
    from tinyagentos.routes.os_events import os_events

    async def first_kind(**state):
        bus = EventBus()
        for kind, source in (("calendar.event_created", "calendar"), ("other.thing", "test")):
            await bus.publish_to("user:u1", SystemEvent(kind=kind, source=source, targets=["user:u1"], payload={}))
        request = _Listening(bus, user_id="u1", **state)
        request.query_params = {}
        frames = (await os_events(request)).body_iterator
        try:
            frame = await asyncio.wait_for(frames.__anext__(), 5)
        finally:
            await frames.aclose()
        return json.loads(frame.split("data: ", 1)[1])["kind"]

    assert await first_kind(via="session") == "calendar.event_created"
    assert await first_kind(via="agent_token", agent_name="helper") == "other.thing"


@pytest.mark.parametrize("state", [
    {"via": "agent_token"},
    {"via": "session", "agent_name": "helper"},
    {"via": "registry_jwt_native_agent"},
])
def test_each_mark_of_an_agent_is_refused_on_its_own(state):
    from fastapi import HTTPException

    from tinyagentos.calendar_http import people_only

    with pytest.raises(HTTPException) as refused:
        people_only(SimpleNamespace(state=SimpleNamespace(**state)))
    assert refused.value.status_code == 403
    assert people_only(SimpleNamespace(state=SimpleNamespace(via="session"))) is None
