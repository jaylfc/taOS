"""Repeating events, etags and the changes feed: what a calendar sync door will stand on."""
from __future__ import annotations

import asyncio
import sqlite3
import threading
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos import calendar_series_store
from tinyagentos.calendar_store import CalendarStore

EVENTS = "/api/calendar/events"
CALS = "/api/calendar/calendars"
CHANGES = "/api/calendar/changes"


@pytest_asyncio.fixture
async def client(client, app):
    app.state.calendar_store = CalendarStore(app.state.data_dir / "calendar.db")
    await app.state.calendar_store.init()
    yield client
    await app.state.calendar_store.close()


async def _calendar(client, name="C"):
    return (await client.post(CALS, json={"name": name})).json()["id"]


async def _series(client, start="2027-03-15T09:00:00+00:00", end="2027-03-15T10:00:00+00:00",
                  rrule="FREQ=WEEKLY", **extra):
    body = {"title": "T", "start": start, "end": end, "tzid": "Europe/London", "rrule": rrule, **extra}
    if body.get("all_day"):
        body.pop("tzid")
    if "calendar_id" not in body:
        body["calendar_id"] = await _calendar(client)
    resp = await client.post(EVENTS, json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _range(client, start, end, **params):
    resp = await client.get(EVENTS, params={"start": start, "end": end, **params})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _starts(client, start, end):
    return [e["start"] for e in await _range(client, start, end)]


MARCH = ("2027-03-15T00:00:00Z", "2027-04-06T00:00:00Z")


@pytest.mark.asyncio
@pytest.mark.parametrize("first,window,expected", [
    ("2027-03-15T09:00:00+00:00", MARCH, [
        "2027-03-15T09:00:00+00:00", "2027-03-22T09:00:00+00:00",
        "2027-03-29T09:00:00+01:00", "2027-04-05T09:00:00+01:00"]),
    ("2027-10-18T09:00:00+01:00", ("2027-10-18T00:00:00+01:00", "2027-11-09T00:00:00Z"), [
        "2027-10-18T09:00:00+01:00", "2027-10-25T09:00:00+01:00",
        "2027-11-01T09:00:00+00:00", "2027-11-08T09:00:00+00:00"]),
])
async def test_a_weekly_event_keeps_its_local_time_over_a_clock_change(client, first, window, expected):
    series = await _series(client, first, first.replace("T09:", "T10:"))
    events = await _range(client, *window)
    assert [e["start"] for e in events] == expected
    assert [e["end"] for e in events] == [s.replace("T09:", "T10:") for s in expected]
    assert {e["id"] for e in events} == {series["id"]}
    assert len({e["recurrence_id"] for e in events}) == 4


@pytest.mark.asyncio
async def test_a_repeating_all_day_event_and_its_exdate(client):
    await _series(client, "2027-03-27", "2027-03-28", all_day=True, rrule="FREQ=DAILY;COUNT=4",
                  exdates=["2027-03-28"])
    assert await _starts(client, "2027-03-01T00:00:00Z", "2027-05-01T00:00:00Z") == [
        "2027-03-27", "2027-03-29", "2027-03-30"]


@pytest.mark.asyncio
async def test_an_exdate_leaves_one_occurrence_out(client):
    series = await _series(client, exdates=["2027-03-29T09:00:00+01:00"])
    assert await _starts(client, *MARCH) == [
        "2027-03-15T09:00:00+00:00", "2027-03-22T09:00:00+00:00", "2027-04-05T09:00:00+01:00"]
    assert series["exdates"] == ["2027-03-29T08:00:00+00:00"]


@pytest.mark.asyncio
async def test_moving_one_occurrence_leaves_the_others(client):
    series = await _series(client)
    third = (await _range(client, *MARCH))[2]["recurrence_id"]
    url = f"{EVENTS}/{series['id']}"
    resp = await client.post(url + "/move", json={
        "occurrence": third, "start": "2027-03-30T14:00:00+01:00", "end": "2027-03-30T15:00:00+01:00"})
    assert resp.status_code == 200, resp.text
    moved = resp.json()
    assert (moved["parent_id"], moved["recurrence_id"], moved["ical_uid"]) == (
        series["id"], third, series["ical_uid"])
    assert await _starts(client, *MARCH) == [
        "2027-03-15T09:00:00+00:00", "2027-03-22T09:00:00+00:00",
        "2027-03-30T14:00:00+01:00", "2027-04-05T09:00:00+01:00"]
    again = await client.patch(url, json={"occurrence": third, "title": "Just this one"})
    assert again.json()["id"] == moved["id"], again.text
    assert sorted(e["title"] for e in await _range(client, *MARCH)) == ["Just this one", "T", "T", "T"]


@pytest.mark.asyncio
async def test_deleting_one_occurrence_and_undoing_it(client):
    series = await _series(client)
    second = (await _range(client, *MARCH))[1]["recurrence_id"]
    url = f"{EVENTS}/{series['id']}"
    assert (await client.delete(url, params={"occurrence": second})).status_code == 200
    assert len(await _starts(client, *MARCH)) == 3
    assert (await client.delete(url, params={"occurrence": second})).status_code == 404
    assert (await client.delete(url, params={"occurrence": "2027-03-16T09:00:00Z"})).status_code == 404
    resp = await client.post(url + "/restore", params={"occurrence": second})
    assert resp.status_code == 200, resp.text
    assert len(await _starts(client, *MARCH)) == 4


@pytest.mark.asyncio
async def test_deleting_a_moved_occurrence_does_not_bring_back_the_original(client):
    series = await _series(client)
    second = (await _range(client, *MARCH))[1]["recurrence_id"]
    moved = (await client.patch(f"{EVENTS}/{series['id']}", json={
        "occurrence": second, "start": "2027-03-23T11:00:00Z", "end": "2027-03-23T12:00:00Z"})).json()
    assert (await client.delete(f"{EVENTS}/{moved['id']}")).status_code == 200
    assert len(await _starts(client, *MARCH)) == 3
    assert (await client.post(f"{EVENTS}/{moved['id']}/restore")).status_code == 200
    assert "2027-03-23T11:00:00+00:00" in await _starts(client, *MARCH)


@pytest.mark.asyncio
async def test_moving_the_series_keeps_the_left_out_occurrence_left_out(client):
    series = await _series(client, exdates=["2027-03-22T09:00:00Z"])
    resp = await client.post(f"{EVENTS}/{series['id']}/move", json={"shift_days": 1})
    assert resp.status_code == 200, resp.text
    assert await _starts(client, *MARCH) == [
        "2027-03-16T09:00:00+00:00", "2027-03-30T09:00:00+01:00"]


@pytest.mark.asyncio
async def test_a_deleted_series_shows_none_of_its_occurrences(client):
    series = await _series(client)
    second = (await _range(client, *MARCH))[1]["recurrence_id"]
    await client.patch(f"{EVENTS}/{series['id']}", json={"occurrence": second, "title": "moved"})
    assert (await client.delete(f"{EVENTS}/{series['id']}")).status_code == 200
    assert await _range(client, *MARCH) == []
    assert (await client.delete(f"{CALS}/{series['calendar_id']}")).status_code == 200


@pytest.mark.asyncio
async def test_only_an_occurrence_of_a_repeating_event_can_be_named(client):
    one = await _series(client, rrule="")
    resp = await client.delete(f"{EVENTS}/{one['id']}", params={"occurrence": "2027-03-15T09:00:00Z"})
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("rrule", [
    "nonsense", "FREQ=SECONDLY", "FREQ=WEEKLY;INTERVAL=0", "FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30",
    "FREQ=DAILY;BYSETPOS=2", "FREQ=WEEKLY;BYDAY=XX", "FREQ=WEEKLY;COUNT=2;UNTIL=20280101T000000Z",
    "FREQ=WEEKLY;UNTIL=20280101", "FREQ=WEEKLY;BOGUS=1", "COUNT=3", "FREQ=DAILY;INTERVAL=7;BYDAY=TU",
    "FREQ=WEEKLY\nDTSTART:20000101",
])
async def test_a_bad_repeat_rule_is_refused_in_a_sentence(client, rrule):
    body = {"title": "T", "calendar_id": await _calendar(client), "tzid": "UTC", "rrule": rrule,
            "start": "2027-03-15T09:00:00Z", "end": "2027-03-15T10:00:00Z"}
    began = time.monotonic()
    resp = await client.post(EVENTS, json=body)
    assert resp.status_code == 400, f"{resp.status_code} {resp.text}"
    assert "repeat" in resp.json()["error"]
    assert time.monotonic() - began < 5
    one = await _series(client, rrule="")
    assert (await client.patch(f"{EVENTS}/{one['id']}", json={"rrule": rrule})).status_code == 400


@pytest.mark.asyncio
async def test_a_rule_without_end_over_a_huge_range_is_refused_quickly(client):
    await _series(client, "1900-01-01T09:00:00Z", "1900-01-01T10:00:00Z", rrule="FREQ=DAILY")
    began = time.monotonic()
    resp = await client.get(EVENTS, params={"start": "1900-01-01T00:00:00Z", "end": "2999-01-01T00:00:00Z"})
    assert resp.status_code == 400, resp.text[:300]
    assert "shorter range" in resp.json()["error"]
    assert time.monotonic() - began < 10
    assert len(await _range(client, "2990-01-01T00:00:00Z", "2990-01-08T00:00:00Z")) == 7


# ------------------------------------------------------------- etag, changes


@pytest.mark.asyncio
async def test_every_write_changes_the_etag_and_an_old_one_gets_412(client):
    series = await _series(client)
    url = f"{EVENTS}/{series['id']}"
    got = await client.get(url)
    assert got.headers["etag"] == f'"{series["etag"]}"'
    old = {"If-Match": got.headers["etag"]}
    answers = await asyncio.gather(*(client.patch(url, json={"title": t}, headers=old) for t in "ab"))
    assert sorted(a.status_code for a in answers) == [200, 412]
    new = (await client.get(url)).json()["etag"]
    assert new != series["etag"]
    for method, path, body in (
        ("PATCH", url, {"title": "c"}),
        ("POST", url + "/move", {"shift_days": 1}),
        ("DELETE", url, None),
        ("POST", url + "/restore", None),
    ):
        resp = await client.request(method, path, json=body, headers=old)
        assert resp.status_code == 412, f"{method} {path}: {resp.status_code}"
    second = (await _range(client, *MARCH))[1]["recurrence_id"]
    assert (await client.patch(url, json={"occurrence": second, "title": "x"},
                               headers={"If-Match": f'"{new}"'})).status_code == 200
    assert (await client.get(url)).json()["etag"] != new  # the series changed with it


async def _changes(client, calendar_id, since=0):
    resp = await client.get(CHANGES, params={"calendar_id": calendar_id, "since": since})
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_changes_since_n_includes_deletes_and_events_moved_away(client, app):
    cal, other = await _calendar(client), await _calendar(client, "Other")
    a = await _series(client, rrule="", calendar_id=cal, title="a")
    b = await _series(client, rrule="", calendar_id=cal, title="b")
    first = await _changes(client, cal)
    assert [e["title"] for e in first["events"]] == ["a", "b"]
    mark = first["change_seq"]
    assert await _changes(client, cal, mark) == {
        "calendar_id": cal, "change_seq": mark, "events": [], "removed": []}
    await client.delete(f"{EVENTS}/{a['id']}")
    await client.patch(f"{EVENTS}/{b['id']}", json={"calendar_id": other})
    later = await _changes(client, cal, mark)
    assert [(e["id"], e["deleted"]) for e in later["events"]] == [(a["id"], True)]
    assert [(r["id"], r["ical_uid"]) for r in later["removed"]] == [(b["id"], b["ical_uid"])]
    assert later["change_seq"] > mark
    assert [e["id"] for e in (await _changes(client, other))["events"]] == [b["id"]]
    listed = {c["id"]: c["change_seq"] for c in (await client.get(CALS)).json()}
    assert listed[cal] == later["change_seq"]


@pytest.mark.asyncio
async def test_another_persons_calendar_gives_nothing(client, app):
    series = await _series(client)
    code = app.state.auth.add_user_invite("user2", "admin")
    app.state.auth.complete_invite("user2", code, "user2", "", "testpass1")
    token = app.state.auth.create_session(user_id=app.state.auth.find_user("user2")["id"], long_lived=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           cookies={"taos_session": token}, event_hooks=csrf_event_hooks()) as other:
        resp = await other.get(CHANGES, params={"calendar_id": series["calendar_id"]})
        assert resp.status_code == 404, resp.text
        assert await _range(other, *MARCH) == []
        for method, params in (("DELETE", {"occurrence": "2027-03-22T09:00:00Z"}),
                               ("PATCH", None)):
            resp = await other.request(method, f"{EVENTS}/{series['id']}", params=params,
                                       json={"title": "x"} if method == "PATCH" else None)
            assert resp.status_code == 404, resp.text
    assert len(await _starts(client, *MARCH)) == 4


@pytest.mark.asyncio
async def test_ical_uid_is_unique_in_a_calendar(client):
    cal, other = await _calendar(client), await _calendar(client, "Other")
    made = await _series(client, calendar_id=cal, ical_uid="abc@example.com")
    assert made["ical_uid"] == "abc@example.com" and made["raw_ics"] == ""
    body = {"title": "T", "calendar_id": cal, "tzid": "UTC", "ical_uid": "abc@example.com",
            "start": "2027-03-15T09:00:00Z", "end": "2027-03-15T10:00:00Z"}
    assert (await client.post(EVENTS, json=body)).status_code == 409
    assert (await client.post(EVENTS, json={**body, "calendar_id": other})).status_code == 200


@pytest.mark.asyncio
async def test_the_first_tables_show_up_in_the_changes_feed(app):
    from test_calendar_engine import FIRST_SCHEMA

    path = app.state.data_dir / "calendar.db"
    with sqlite3.connect(path) as db:
        db.executescript(FIRST_SCHEMA)
    async with app.router.lifespan_context(app):
        changes = await app.state.calendar_store.changes("cal-old", "u", 0)
        assert sorted(e["id"] for e in changes["events"]) == ["evt-day", "evt-timed"]
        assert all(e["etag"] and e["ical_uid"] == e["id"] for e in changes["events"])


@pytest.mark.asyncio
async def test_an_occurrence_in_the_missing_spring_hour_is_shown_and_can_be_deleted(client):
    series = await _series(client, "2027-03-27T01:30:00+00:00", "2027-03-27T02:00:00+00:00", rrule="FREQ=DAILY")
    day = ("2027-03-28T00:00:00+00:00", "2027-03-29T00:00:00+01:00")
    events = await _range(client, *day)
    assert [e["start"] for e in events] == ["2027-03-28T02:30:00+01:00"]
    resp = await client.delete(f"{EVENTS}/{series['id']}", params={"occurrence": events[0]["recurrence_id"]})
    assert resp.status_code == 200, resp.text
    assert await _range(client, *day) == []


@pytest.mark.asyncio
async def test_a_series_moved_to_another_calendar_takes_its_changed_occurrences(client):
    series = await _series(client)
    second = (await _range(client, *MARCH))[1]["recurrence_id"]
    one = (await client.patch(f"{EVENTS}/{series['id']}", json={"occurrence": second, "title": "one"})).json()
    other = await _calendar(client, "Other")
    mark = (await _changes(client, series["calendar_id"]))["change_seq"]
    resp = await client.patch(f"{EVENTS}/{series['id']}", json={"calendar_id": other})
    assert resp.status_code == 200, resp.text
    left = await _changes(client, series["calendar_id"], mark)
    assert sorted(r["id"] for r in left["removed"]) == sorted([series["id"], one["id"]])
    assert sorted(e["id"] for e in (await _changes(client, other))["events"]) == sorted([series["id"], one["id"]])


@pytest.mark.asyncio
async def test_a_series_moved_by_its_own_step_keeps_two_neighbouring_changes(client):
    series = await _series(client)
    url = f"{EVENTS}/{series['id']}"
    keys = [e["recurrence_id"] for e in await _range(client, *MARCH)]
    for key, title in zip(keys[1:3], ("second", "third")):
        await client.patch(url, json={"occurrence": key, "title": title})
    resp = await client.post(url + "/move", json={"shift_days": 7})
    assert resp.status_code == 200, resp.text
    events = await _range(client, "2027-03-22T00:00:00Z", "2027-04-06T00:00:00Z")
    # The changed two keep their own times; the series' other weeks surround them.
    assert sorted((e["start"][:10], e["title"]) for e in events) == [
        ("2027-03-22", "T"), ("2027-03-22", "second"), ("2027-03-29", "third")]


@pytest.mark.asyncio
async def test_looking_for_an_occurrence_does_not_hold_up_the_event_loop(client, monkeypatch):
    series = await _series(client)
    second = (await _range(client, *MARCH))[1]["recurrence_id"]
    real, on = calendar_series_store.is_occurrence, []

    def seen(*args):
        on.append(threading.current_thread() is threading.main_thread())
        return real(*args)

    monkeypatch.setattr(calendar_series_store, "is_occurrence", seen)
    resp = await client.delete(f"{EVENTS}/{series['id']}", params={"occurrence": second})
    assert resp.status_code == 200, resp.text
    assert on == [False]
