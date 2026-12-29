# SPDX-License-Identifier: AGPL-3.0-or-later
"""The calendar half of the fake controller, in the shapes of tinyagentos/routes/calendar.py and
calendar_events.py: records as calendar_schema.event_from_row gives them, `version` checks that answer
409 with `current`, repeating events as occurrences with a `recurrence_id`, one-occurrence changes as
rows with a `parent_id`, soft delete and restore, and `calendar.event_*` frames on the OS stream.

Only DAILY, WEEKLY (no BY parts) and MONTHLY rules are worked out: enough to draw a series.

Control (`POST /__fake/config`): `calendars` / `events` replace the rows (partial records are filled),
`external` = {op: patch|create|delete, id?, fields?} is a change made somewhere else (version up, frame
sent), `calendar_fail_write` = a status for the next write.
"""
import copy
import time
import urllib.parse
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

USER = "alex"
PREFIX = "/api/calendar/"
EVENT_FIELDS = {"title", "start", "end", "tzid", "all_day", "calendar_id", "location", "notes",
                "attendees", "rrule", "exdates", "ical_uid"}
PATCH_FIELDS = (EVENT_FIELDS - {"ical_uid"}) | {"occurrence", "version"}
MOVE_FIELDS = {"start", "end", "shift_days", "occurrence", "version"}


def calendar_row(**over):
    now = int(time.time())
    row = dict(id="cal-%s" % uuid.uuid4().hex[:12], user_id=USER, name="Calendar", color="#3b82f6",
               description="", is_default=False, created_at=now, updated_at=now, version=1, change_seq=1,
               deleted=False, deleted_at=None)
    row.update(over)
    return row


def event_row(**over):
    now = int(time.time())
    eid = over.get("id") or "evt-%s" % uuid.uuid4().hex[:12]
    row = dict(id=eid, calendar_id="", user_id=USER, title="", all_day=False, location="", notes="",
               attendees=[], deleted=False, deleted_at=None, created_at=now, updated_at=now,
               ical_uid=str(uuid.uuid4()), version=1, tzid="", rrule="", exdates=[], recurrence_id="",
               parent_id="", raw_ics="", etag=uuid.uuid4().hex, change_seq=1, start="", end="")
    row.update(over)
    if not row["all_day"] and not row["tzid"]:
        row["tzid"] = "Europe/London"
    return row


def reset(state):
    state.update(calendars=[], events=[], calendar_calls=[], calendar_fail_write=0)


def control(state, b, queues):
    if "calendars" in b:
        state["calendars"] = [calendar_row(**c) for c in b["calendars"]]
    if "events" in b:
        state["events"] = [event_row(**_localised(e)) for e in b["events"]]
    if "calendar_fail_write" in b:
        state["calendar_fail_write"] = b["calendar_fail_write"]
    if "external" in b:
        x = b["external"]
        if x["op"] == "create":
            ev = event_row(**_localised(x["fields"]))
            state["events"].append(ev)
        else:
            ev = _find(state, x["id"])
            if x["op"] == "delete":
                ev["deleted"] = True
            else:
                ev.update(_localised(x.get("fields", {}), ev))
            _touch(ev)
        _push(queues, "calendar.event_updated", ev["id"])


def stats(state):
    return {"calendar_calls": copy.deepcopy(state["calendar_calls"]),
            "calendar_events": copy.deepcopy(state["events"]),
            "calendar_calendars": copy.deepcopy(state["calendars"])}


def handle(h, state, verb, path, query):
    if not path.startswith(PREFIX):
        return False
    verb = h.command  # the controller fake hands PUT and PATCH on as DELETE
    body = h.body() if verb != "GET" else {}
    q = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
    state["calendar_calls"].append({"method": verb, "path": path, "query": q, "body": body})
    if verb != "GET" and state["calendar_fail_write"]:
        status, state["calendar_fail_write"] = state["calendar_fail_write"], 0
        h.send_json({"detail": "agents have no access to the calendar" if status == 403 else "no"}, status)
        return True
    try:
        status, answer, changed = _route(state, verb, path[len(PREFIX):].strip("/").split("/"), q, body)
    except Refused as e:
        status, answer, changed = e.status, e.body, None
    h.send_json(answer, status)
    if changed:
        _push(list(state["sse_queues"]), *changed)
    return True


class Refused(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.body = status, {"error": message, **extra}


def _push(queues, kind, row_id):
    for q in queues:
        q.put(("data", {"kind": kind, "id": row_id, "ts": time.time()}))


def _only(body, allowed):
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise Refused(422, "unknown field: %s" % ", ".join(unknown))


def _instant(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise Refused(400, "invalid ISO datetime: %r" % value) from None
    if parsed.tzinfo is None:
        raise Refused(400, "datetime requires timezone offset: %r" % value)
    return parsed


def _localised(fields, old=None):
    """Times as the API gives them: dates, or ISO in the event's zone."""
    out = dict(fields)
    all_day = out.get("all_day", old["all_day"] if old else False)
    zone = out.get("tzid") or (old["tzid"] if old else "") or "Europe/London"
    for key in ("start", "end"):
        if key in out and not all_day:
            out[key] = _instant(out[key]).astimezone(ZoneInfo(zone)).isoformat()
    return out


def _find(state, event_id, include_deleted=False):
    for e in state["events"]:
        if e["id"] == event_id and (include_deleted or not e["deleted"]):
            return e
    raise Refused(404, "not found")


def _calendar(state, cal_id, include_deleted=False):
    for c in state["calendars"]:
        if c["id"] == cal_id and (include_deleted or not c["deleted"]):
            return c
    raise Refused(404, "calendar not found")


def _touch(row):
    row["version"] += 1
    row["change_seq"] += 1
    row["updated_at"] = int(time.time())
    if "etag" in row:
        row["etag"] = uuid.uuid4().hex


def _check_version(row, version):
    if version is not None and int(version) != row["version"]:
        raise Refused(409, "version conflict", current=copy.deepcopy(row))


# ---- repeating events ----------------------------------------------------

def _key(start, all_day):
    return start if all_day else _instant(start).astimezone(timezone.utc).isoformat()


def _occurrences(series, until):
    """(key, start, end) of a series up to the date *until*."""
    parts = dict(p.split("=") for p in series["rrule"].split(";"))
    freq, step = parts["FREQ"], int(parts.get("INTERVAL", 1))
    count = int(parts.get("COUNT", 2000))
    zone = ZoneInfo(series["tzid"]) if not series["all_day"] else None
    parse = date.fromisoformat if series["all_day"] else (lambda v: _instant(v).astimezone(zone))
    first, last = parse(series["start"]), parse(series["end"])
    for n in range(count):
        if freq == "MONTHLY":
            month = first.month - 1 + n * step
            start = first.replace(year=first.year + month // 12, month=month % 12 + 1)
        else:
            start = first + timedelta(days=n * step * (7 if freq == "WEEKLY" else 1))
        day = start if series["all_day"] else start.date()
        if day > until:
            return
        end = start + (last - first)
        yield _key(start.isoformat(), series["all_day"]), start.isoformat(), end.isoformat()


def _overlaps(e, start, end):
    if e["all_day"]:
        first, after = start.date().isoformat(), (end - timedelta(microseconds=1)).date() + timedelta(days=1)
        return e["start"] < after.isoformat() and e["end"] > first
    s, t = _instant(e["start"]), _instant(e["end"])
    return s < end and (t > start or (s == t and s >= start))


def _range(state, start, end, calendar_id):
    overridden = {}
    for e in state["events"]:
        if e["parent_id"] and not e["deleted"]:
            overridden.setdefault(e["parent_id"], set()).add(e["recurrence_id"])
    gone = {e["id"] for e in state["events"] if e["deleted"]}
    out = []
    for e in state["events"]:
        if e["deleted"] or e["parent_id"] in gone or (calendar_id and e["calendar_id"] != calendar_id):
            continue
        if not e["rrule"]:
            if _overlaps(e, start, end):
                out.append(copy.deepcopy(e))
            continue
        for key, s, t in _occurrences(e, end.date() + timedelta(days=1)):
            if key in e["exdates"] or key in overridden.get(e["id"], ()):
                continue
            one = dict(copy.deepcopy(e), start=s, end=t, recurrence_id=key)
            if _overlaps(one, start, end):
                out.append(one)
    return sorted(out, key=lambda e: (e["start"], e["id"]))


def _occurrence(state, series, wanted):
    """(key, start, end) of the occurrence a caller named, or 404."""
    key = wanted if series["all_day"] else _instant(wanted).astimezone(timezone.utc).isoformat()
    for found in _occurrences(series, date.fromisoformat(key[:10]) + timedelta(days=2)):
        if found[0] == key:
            return found
    raise Refused(404, "this event has no such occurrence")


def _changed_row(state, series_id, key):
    return next((e for e in state["events"] if e["parent_id"] == series_id and e["recurrence_id"] == key), None)


def _retime(row, body):
    if body.get("shift_days") is not None:
        step = timedelta(days=body["shift_days"])
        for k in ("start", "end"):
            if row["all_day"]:
                row[k] = (date.fromisoformat(row[k]) + step).isoformat()
            else:
                local = _instant(row[k]).astimezone(ZoneInfo(row["tzid"]))
                row[k] = (local + step).isoformat()
        return
    all_day = row["all_day"] if body.get("all_day") is None else body["all_day"]
    if all_day != row["all_day"] and (body.get("start") is None or body.get("end") is None):
        raise Refused(400, "changing all_day needs both start and end")
    zone = body.get("tzid") or row["tzid"] or "Europe/London"
    for k in ("start", "end"):
        if body.get(k) is not None:
            row[k] = body[k] if all_day else _instant(body[k]).astimezone(ZoneInfo(zone)).isoformat()
    row["all_day"], row["tzid"] = all_day, "" if all_day else zone
    bad = row["start"] >= row["end"] if all_day else _instant(row["start"]) > _instant(row["end"])
    if bad:
        raise Refused(400, "start must be before end")


def _apply(row, body):
    for k in ("title", "location", "notes", "attendees", "calendar_id", "rrule", "exdates"):
        if body.get(k) is not None:
            row[k] = body[k]
    if any(body.get(k) is not None for k in ("start", "end", "tzid", "all_day", "shift_days")):
        _retime(row, body)


def _write(state, event, body, occurrence, version):
    """PATCH or move: the whole record, or one occurrence of a series."""
    if occurrence is None:
        _check_version(event, version)
        changed = copy.deepcopy(event)
        _apply(changed, body)
        event.update(changed)
        _touch(event)
        if event["parent_id"]:
            _touch(_find(state, event["parent_id"]))
        return event
    if not event["rrule"]:
        raise Refused(400, "this event does not repeat, so it has no occurrence to name")
    _check_version(event, version)
    key, s, t = _occurrence(state, event, occurrence)
    one = _changed_row(state, event["id"], key)
    if one is None:
        one = event_row(**dict(copy.deepcopy(event), id=None, start=s, end=t, rrule="", exdates=[],
                               parent_id=event["id"], recurrence_id=key, version=1))
        one["id"] = "evt-%s" % uuid.uuid4().hex[:12]
        changed = copy.deepcopy(one)
        _apply(changed, body)
        state["events"].append(changed)
        one = changed
    else:
        changed = copy.deepcopy(one)
        _apply(changed, body)
        one.update(changed, deleted=False)
        _touch(one)
    _touch(event)
    return one


def _route(state, verb, parts, q, body):
    kind = parts[0]
    if kind == "calendars":
        return _calendars(state, verb, parts[1:], q, body)
    if kind != "events":
        raise Refused(404, "not found")
    if len(parts) == 1:
        if verb == "GET":
            start, end = _instant(q.get("start")), _instant(q.get("end"))
            if start >= end:
                raise Refused(400, "start must be before end")
            return 200, _range(state, start, end, q.get("calendar_id")), None
        _only(body, EVENT_FIELDS)
        if not body.get("title", "").strip():
            raise Refused(422, "title: must not be empty")
        _calendar(state, body.get("calendar_id"))
        all_day = body.get("all_day", False)
        if not all_day and not body.get("tzid"):
            raise Refused(400, "a timed event needs a tzid (an IANA name such as Europe/London)")
        row = event_row(**_localised(body))
        state["events"].append(row)
        return 200, row, ("calendar.event_created", row["id"])
    event_id = parts[1]
    occurrence = q.get("occurrence", body.get("occurrence"))
    version = q.get("version", body.get("version"))
    action = parts[2] if len(parts) > 2 else ""
    if action == "restore":
        event = _find(state, event_id, include_deleted=True)
        if event["parent_id"]:
            occurrence, event = event["recurrence_id"], _find(state, event["parent_id"])
        _check_version(event, version)
        if occurrence is None:
            event["deleted"] = False
        else:
            event["exdates"] = [k for k in event["exdates"] if k != occurrence]
            one = _changed_row(state, event["id"], occurrence)
            if one:
                one["deleted"] = False
        _touch(event)
        return 200, {"status": "restored", "event": event}, ("calendar.event_updated", event["id"])
    event = _find(state, event_id)
    if verb == "GET":
        return 200, event, None
    if verb == "DELETE":
        if event["parent_id"]:
            _check_version(event, version)
            occurrence, version, event = event["recurrence_id"], None, _find(state, event["parent_id"])
        _check_version(event, version)
        if occurrence is None:
            event["deleted"] = True
        else:
            key = _occurrence(state, event, occurrence)[0]
            if key in event["exdates"]:
                raise Refused(404, "this event has no such occurrence")
            event["exdates"] = sorted(event["exdates"] + [key])
            one = _changed_row(state, event["id"], key)
            if one:
                one["deleted"] = True
        _touch(event)
        return 200, {"status": "deleted", "event": event}, ("calendar.event_deleted", event["id"])
    if action == "move":
        _only(body, MOVE_FIELDS)
        by_days = body.get("shift_days") is not None
        times = (body.get("start"), body.get("end"))
        if (by_days and any(times)) or (not by_days and not all(times)):
            raise Refused(400, "must provide start+end OR shift_days")
    else:
        _only(body, PATCH_FIELDS)
        if occurrence is not None and any(body.get(k) is not None for k in ("calendar_id", "rrule", "exdates")):
            raise Refused(400, "one occurrence has no rrule, exdates or calendar of its own")
    fields = {k: v for k, v in body.items() if k not in ("version", "occurrence")}
    row = _write(state, event, fields, occurrence, version)
    return 200, row, ("calendar.event_updated", row["id"])


def _calendars(state, verb, parts, q, body):
    if not parts:
        if verb == "GET":
            return 200, [c for c in state["calendars"] if not c["deleted"]], None
        _only(body, {"name", "color", "description", "is_default"})
        row = calendar_row(**body)
        state["calendars"].append(row)
        return 200, row, ("calendar.event_created", row["id"])
    raise Refused(404, "not found")
