"""taosctl calendar -- manage calendars and events."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

NOUN = "calendar"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="Manage calendars and events")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    # list calendars
    lp = verbs.add_parser("list", help="List calendars")
    lp.set_defaults(func=_list_calendars)

    # create calendar
    cp = verbs.add_parser("create", help="Create a calendar")
    cp.add_argument("--name", required=True, help="Calendar name")
    cp.add_argument("--color", default="#3b82f6", help="Hex color (default: #3b82f6)")
    cp.add_argument("--description", default="", help="Calendar description")
    cp.add_argument("--default", action="store_true", help="Set as default calendar")
    cp.set_defaults(func=_create_calendar)

    # list events
    lep = verbs.add_parser("list-events", help="List events in a date range")
    lep.add_argument("--start", required=True, help="ISO datetime with timezone (inclusive)")
    lep.add_argument("--end", required=True, help="ISO datetime with timezone (inclusive)")
    lep.add_argument("--calendar-id", help="Filter by calendar")
    lep.add_argument("--include-deleted", action="store_true", help="Include soft-deleted events")
    lep.set_defaults(func=_list_events)

    # create event
    cep = verbs.add_parser("create-event", help="Create an event")
    cep.add_argument("--title", required=True, help="Event title")
    cep.add_argument("--start", required=True, help="ISO datetime with timezone")
    cep.add_argument("--end", required=True, help="ISO datetime with timezone")
    cep.add_argument("--all-day", action="store_true", help="All-day event")
    cep.add_argument("--calendar-id", required=True, help="Calendar ID")
    cep.add_argument("--location", default="", help="Event location")
    cep.add_argument("--notes", default="", help="Event notes")
    cep.add_argument("--attendees", default="", help="JSON array of attendees [{name,email,status}]")
    cep.set_defaults(func=_create_event)

    # move event
    mep = verbs.add_parser("move", help="Move an event (by shift_days or new start/end)")
    mep.add_argument("event_id", help="Event ID")
    mep.add_argument("--shift-days", type=int, help="Shift event by N days (e.g. 7 for next week)")
    mep.add_argument("--start", help="New start ISO datetime with timezone")
    mep.add_argument("--end", help="New end ISO datetime with timezone")
    mep.set_defaults(func=_move_event)

    # delete event
    dep = verbs.add_parser("delete", help="Soft-delete an event")
    dep.add_argument("event_id", help="Event ID")
    dep.set_defaults(func=_delete_event)

    # seed demo data
    sep = verbs.add_parser("seed-demo", help="Seed demo calendars and events")
    sep.set_defaults(func=_seed_demo)


def _parse_iso(val: str) -> float:
    dt = datetime.fromisoformat(val)
    if dt.tzinfo is None:
        raise SystemExit(f"datetime requires timezone offset: {val!r}")
    return dt.timestamp()


def _fmt_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _list_calendars(args, client):
    return client.get("/api/calendar/calendars")


def _create_calendar(args, client):
    body = {
        "name": args.name,
        "color": args.color,
        "description": args.description,
        "is_default": args.default,
    }
    return client.post("/api/calendar/calendars", body=body)


def _list_events(args, client):
    params = {
        "start": args.start,
        "end": args.end,
    }
    if args.calendar_id:
        params["calendar_id"] = args.calendar_id
    if args.include_deleted:
        params["include_deleted"] = "true"
    return client.get("/api/calendar/events", params=params)


def _create_event(args, client):
    attendees = []
    if args.attendees:
        try:
            attendees = json.loads(args.attendees)
        except json.JSONDecodeError as e:
            raise SystemExit(f"invalid attendees JSON: {e}")
    body = {
        "title": args.title,
        "start": args.start,
        "end": args.end,
        "all_day": args.all_day,
        "calendar_id": args.calendar_id,
        "location": args.location,
        "notes": args.notes,
        "attendees": attendees,
    }
    return client.post("/api/calendar/events", body=body)


def _move_event(args, client):
    if args.shift_days is None and (args.start is None or args.end is None):
        raise SystemExit("must provide --shift-days OR both --start and --end")
    body = {}
    if args.shift_days is not None:
        body["shift_days"] = args.shift_days
    else:
        body["start"] = args.start
        body["end"] = args.end
    return client.post(f"/api/calendar/events/{args.event_id}/move", body=body)


def _delete_event(args, client):
    return client.delete(f"/api/calendar/events/{args.event_id}")


def _seed_demo(args, client):
    """Seed demo calendars and events for testing."""
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()

    # Create default calendar
    cal = client.post(
        "/api/calendar/calendars",
        body={"name": "Personal", "color": "#3b82f6", "description": "Personal calendar", "is_default": True},
    )
    cal_id = cal["id"]
    print(f"Created calendar: {cal['name']} ({cal_id})", file=sys.stderr)

    # Create work calendar
    cal2 = client.post(
        "/api/calendar/calendars",
        body={"name": "Work", "color": "#ef4444", "description": "Work calendar", "is_default": False},
    )
    cal2_id = cal2["id"]
    print(f"Created calendar: {cal2['name']} ({cal2_id})", file=sys.stderr)

    # Create events
    events = [
        {
            "title": "Team standup",
            "start": today_start.replace("T00:00:00", "T09:00:00"),
            "end": today_start.replace("T00:00:00", "T09:30:00"),
            "calendar_id": cal2_id,
            "location": "Meeting room A",
        },
        {
            "title": "Lunch with Sarah",
            "start": today_start.replace("T00:00:00", "T12:30:00"),
            "end": today_start.replace("T00:00:00", "T13:30:00"),
            "calendar_id": cal_id,
            "location": "Cafe downtown",
        },
        {
            "title": "Project review",
            "start": today_start.replace("T00:00:00", "T15:00:00"),
            "end": today_start.replace("T00:00:00", "T16:00:00"),
            "calendar_id": cal2_id,
            "notes": "Q4 planning",
        },
        {
            "title": "Gym",
            "start": today_start.replace("T00:00:00", "T18:00:00"),
            "end": today_start.replace("T00:00:00", "T19:00:00"),
            "calendar_id": cal_id,
        },
    ]

    for ev in events:
        created = client.post("/api/calendar/events", body=ev)
        print(f"Created event: {created['title']} ({created['id']})", file=sys.stderr)

    return {"calendars": [cal, cal2], "events": events}
