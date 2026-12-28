"""Tests for the taosctl calendar command group."""
from __future__ import annotations

import pytest

from tinyagentos.cli.taosctl import __main__ as cli_main
from tinyagentos.cli.taosctl.commands.calendar import (
    _list_calendars,
    _create_calendar,
    _list_events,
    _create_event,
    _move_event,
    _delete_event,
)


class _FakeClient:
    def __init__(self, *a, **k):
        self.calls = []
        self.base_url = "http://x"
        self.token = "t"
        self._responses = {}

    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        return self._responses.get(path, {"items": []})

    def post(self, path, body=None, params=None):
        self.calls.append(("POST", path, body))
        if path == "/api/calendar/calendars":
            return {"id": "cal-abc123", "name": body.get("name"), "color": body.get("color", "#3b82f6")}
        if path == "/api/calendar/events":
            return {"id": "evt-xyz789", "title": body.get("title")}
        if "/move" in path:
            return {"id": "evt-xyz789", "title": body.get("title", "Moved"), "start": 1234567890.0}
        if "/restore" in path:
            return {"status": "restored"}
        return {"status": "ok"}

    def request(self, method, path, body=None, params=None):
        self.calls.append((method, path, body))
        return {"status": "ok"}

    def delete(self, path):
        self.calls.append(("DELETE", path))
        return {"status": "deleted"}


def _run(monkeypatch, argv, fake):
    monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
    return cli_main.main(argv)


# ---------------------------------------------------------------------------
# calendar list
# ---------------------------------------------------------------------------

def test_calendar_list_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["calendar", "list"], fake)
    assert rc == 0
    assert ("GET", "/api/calendar/calendars", None) in fake.calls


# ---------------------------------------------------------------------------
# calendar create
# ---------------------------------------------------------------------------

def test_calendar_create_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(
        monkeypatch,
        ["calendar", "create", "--name", "Personal", "--color", "#ef4444", "--default"],
        fake,
    )
    assert rc == 0
    # Check that the call was made with expected fields (description is added by default)
    assert any(
        call[0] == "POST" and call[1] == "/api/calendar/calendars" and
        call[2].get("name") == "Personal" and
        call[2].get("color") == "#ef4444" and
        call[2].get("is_default") is True
        for call in fake.calls
    )


# ---------------------------------------------------------------------------
# calendar list-events
# ---------------------------------------------------------------------------

def test_calendar_list_events_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(
        monkeypatch,
        ["calendar", "list-events", "--start", "2024-01-01T00:00:00+00:00", "--end", "2024-01-02T00:00:00+00:00"],
        fake,
    )
    assert rc == 0
    assert any(
        call[0] == "GET" and call[1] == "/api/calendar/events" and call[2] is not None
        for call in fake.calls
    )


def test_calendar_list_events_passes_calendar_filter(monkeypatch):
    fake = _FakeClient()
    rc = _run(
        monkeypatch,
        [
            "calendar",
            "list-events",
            "--start",
            "2024-01-01T00:00:00+00:00",
            "--end",
            "2024-01-02T00:00:00+00:00",
            "--calendar-id",
            "cal-123",
        ],
        fake,
    )
    assert rc == 0
    called = False
    for call in fake.calls:
        if call[0] == "GET" and call[1] == "/api/calendar/events":
            params = call[2] or {}
            assert params.get("calendar_id") == "cal-123"
            called = True
    assert called


# ---------------------------------------------------------------------------
# calendar create-event
# ---------------------------------------------------------------------------

def test_calendar_create_event_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(
        monkeypatch,
        [
            "calendar",
            "create-event",
            "--title",
            "Meeting",
            "--start",
            "2024-01-01T09:00:00+00:00",
            "--end",
            "2024-01-01T10:00:00+00:00",
            "--calendar-id",
            "cal-123",
            "--location",
            "Room A",
            "--attendees",
            '[{"name": "Alice", "email": "alice@example.com"}]',
        ],
        fake,
    )
    assert rc == 0
    assert any(
        call[0] == "POST" and call[1] == "/api/calendar/events" and call[2] is not None
        for call in fake.calls
    )


# ---------------------------------------------------------------------------
# calendar move
# ---------------------------------------------------------------------------

def test_calendar_move_shift_days(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["calendar", "move", "evt-123", "--shift-days", "7"], fake)
    assert rc == 0
    assert ("POST", "/api/calendar/events/evt-123/move", {"shift_days": 7}) in fake.calls


def test_calendar_move_start_end(monkeypatch):
    fake = _FakeClient()
    rc = _run(
        monkeypatch,
        [
            "calendar",
            "move",
            "evt-123",
            "--start",
            "2024-01-08T09:00:00+00:00",
            "--end",
            "2024-01-08T10:00:00+00:00",
        ],
        fake,
    )
    assert rc == 0
    assert any(
        call[0] == "POST"
        and call[1] == "/api/calendar/events/evt-123/move"
        and call[2] is not None
        and call[2].get("start") == "2024-01-08T09:00:00+00:00"
        for call in fake.calls
    )


def test_calendar_move_rejects_no_shift_or_start_end(monkeypatch):
    fake = _FakeClient()
    with pytest.raises(SystemExit):
        _run(monkeypatch, ["calendar", "move", "evt-123"], fake)
    assert ("POST", "/api/calendar/events/evt-123/move") not in [c[:2] for c in fake.calls]


# ---------------------------------------------------------------------------
# calendar delete
# ---------------------------------------------------------------------------

def test_calendar_delete_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["calendar", "delete", "evt-123"], fake)
    assert rc == 0
    assert ("DELETE", "/api/calendar/events/evt-123") in fake.calls


# ---------------------------------------------------------------------------
# calendar seed-demo
# ---------------------------------------------------------------------------

def test_calendar_seed_demo(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["calendar", "seed-demo"], fake)
    assert rc == 0
    # Should create 2 calendars and 4 events
    post_cal = [c for c in fake.calls if c[0] == "POST" and c[1] == "/api/calendar/calendars"]
    post_evt = [c for c in fake.calls if c[0] == "POST" and c[1] == "/api/calendar/events"]
    assert len(post_cal) == 2
    assert len(post_evt) == 4


# ---------------------------------------------------------------------------
# Direct function tests
# ---------------------------------------------------------------------------

def test_list_calendars_func():
    fake = _FakeClient()
    result = _list_calendars(None, fake)
    assert result == {"items": []}
    assert ("GET", "/api/calendar/calendars", None) in fake.calls


def test_create_calendar_func():
    fake = _FakeClient()
    class Args:
        name = "Test Cal"
        color = "#123456"
        description = "Desc"
        default = False
    result = _create_calendar(Args(), fake)
    assert result["name"] == "Test Cal"
    assert any(
        call[0] == "POST" and call[1] == "/api/calendar/calendars" and
        call[2].get("name") == "Test Cal" and
        call[2].get("color") == "#123456" and
        call[2].get("is_default") is False
        for call in fake.calls
    )


def test_list_events_func():
    fake = _FakeClient()
    class Args:
        start = "2024-01-01T00:00:00+00:00"
        end = "2024-01-02T00:00:00+00:00"
        calendar_id = None
        include_deleted = False
    _list_events(Args(), fake)
    assert ("GET", "/api/calendar/events", {"start": "2024-01-01T00:00:00+00:00", "end": "2024-01-02T00:00:00+00:00"}) in fake.calls


def test_create_event_func():
    fake = _FakeClient()
    class Args:
        title = "Test"
        start = "2024-01-01T09:00:00+00:00"
        end = "2024-01-01T10:00:00+00:00"
        all_day = False
        calendar_id = "cal-123"
        location = "Room"
        notes = "Notes"
        attendees = ""
    result = _create_event(Args(), fake)
    assert result["title"] == "Test"
    assert any(
        call[0] == "POST" and call[1] == "/api/calendar/events" and
        call[2].get("title") == "Test" and
        call[2].get("calendar_id") == "cal-123"
        for call in fake.calls
    )


def test_move_event_func_shift():
    fake = _FakeClient()
    class Args:
        event_id = "evt-123"
        shift_days = 7
        start = None
        end = None
    _move_event(Args(), fake)
    assert ("POST", "/api/calendar/events/evt-123/move", {"shift_days": 7}) in fake.calls


def test_delete_event_func():
    fake = _FakeClient()
    class Args:
        event_id = "evt-123"
    _delete_event(Args(), fake)
    assert ("DELETE", "/api/calendar/events/evt-123") in fake.calls


def test_seed_demo_keeps_stdout_for_the_result(capsys):
    from tinyagentos.cli.taosctl.commands.calendar import _seed_demo

    class Client:
        def post(self, path, body=None):
            return {"id": "x", "name": "n", "title": "t"}

    _seed_demo(None, Client())
    out = capsys.readouterr()
    assert out.out == ""
    assert "Created calendar" in out.err


@pytest.mark.parametrize("argv,call", [
    (["calendar", "create-event", "--title", "T", "--start", "s", "--end", "e", "--calendar-id", "c",
      "--tzid", "Europe/London", "--rrule", "FREQ=WEEKLY", "--exdate", "d1", "--exdate", "d2"],
     ("POST", "/api/calendar/events", {
         "title": "T", "start": "s", "end": "e", "all_day": False, "calendar_id": "c", "location": "",
         "notes": "", "attendees": [], "tzid": "Europe/London", "rrule": "FREQ=WEEKLY",
         "exdates": ["d1", "d2"]})),
    (["calendar", "move", "evt-1", "--shift-days", "7", "--version", "3"],
     ("POST", "/api/calendar/events/evt-1/move", {"shift_days": 7, "version": 3})),
    (["calendar", "delete", "evt-1", "--version", "3"],
     ("DELETE", "/api/calendar/events/evt-1", {"version": 3})),
    (["calendar", "restore", "evt-1"], ("POST", "/api/calendar/events/evt-1/restore", None)),
    (["calendar", "update-event", "evt-1", "--title", "N", "--version", "2"],
     ("PATCH", "/api/calendar/events/evt-1", {"title": "N", "version": 2})),
    (["calendar", "delete-calendar", "cal-1"], ("DELETE", "/api/calendar/calendars/cal-1", None)),
    (["calendar", "restore-calendar", "cal-1"], ("POST", "/api/calendar/calendars/cal-1/restore", None)),
    (["calendar", "move", "evt-1", "--shift-days", "1", "--occurrence", "o"],
     ("POST", "/api/calendar/events/evt-1/move", {"shift_days": 1, "occurrence": "o"})),
    (["calendar", "delete", "evt-1", "--occurrence", "o"],
     ("DELETE", "/api/calendar/events/evt-1", {"occurrence": "o"})),
    (["calendar", "restore", "evt-1", "--occurrence", "o"],
     ("POST", "/api/calendar/events/evt-1/restore?occurrence=o", None)),
    (["calendar", "changes", "cal-1", "--since", "4"],
     ("GET", "/api/calendar/changes", {"calendar_id": "cal-1", "since": 4})),
])
def test_the_command_line_can_do_what_the_api_does(monkeypatch, argv, call):
    class Client(_FakeClient):
        def post(self, path, body=None, params=None):
            self.calls.append(("POST", path, body))
            return {}

        def patch(self, path, body=None):
            self.calls.append(("PATCH", path, body))
            return {}

        def delete(self, path, params=None):
            self.calls.append(("DELETE", path, params))
            return {}

    fake = Client()
    assert _run(monkeypatch, argv, fake) == 0
    assert call in fake.calls
