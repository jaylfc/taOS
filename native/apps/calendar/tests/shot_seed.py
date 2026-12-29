#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The made-up week the calendar pictures show, as a fake controller config body."""
import json
import sys

CALENDARS = [("work", "Work", "#3b82f6"), ("home", "Personal", "#22c55e"), ("team", "Team", "#a855f7")]
SAM = {"name": "Sam Carter", "email": "sam@example.org"}
MAYA = {"name": "Maya Lind", "email": "maya@example.org"}


def timed(eid, cal, title, day, start, end, **more):
    month = "12" if day >= 28 else "01"
    year = 2026 if day >= 28 else 2027
    stamp = lambda t: "%d-%s-%02dT%s:00+00:00" % (year, month, day, t)
    return dict(id=eid, calendar_id=cal, title=title, start=stamp(start), end=stamp(end), **more)


EVENTS = [
    timed("standup", "team", "Stand-up", 28, "09:00", "09:30", rrule="FREQ=DAILY;COUNT=5"),
    timed("review", "work", "Release review", 28, "13:00", "14:30", attendees=[SAM]),
    timed("design", "work", "Design sync", 29, "10:00", "11:00", attendees=[SAM, MAYA], location="Room 2",
          notes="Walk through the new week view and agree what ships first."),
    timed("lunch", "home", "Lunch with Maya", 29, "12:30", "13:30", attendees=[MAYA], location="Corner cafe"),
    timed("call", "work", "Customer call", 29, "10:30", "11:30", attendees=[{"name": "Priya Nair", "email": ""}]),
    timed("focus", "home", "Focus time", 30, "09:00", "12:00"),
    timed("plan", "team", "Planning", 30, "14:00", "15:00", attendees=[SAM]),
    timed("dentist", "home", "Dentist", 31, "11:00", "11:45"),
    timed("wrap", "work", "Year wrap-up", 31, "15:00", "16:30"),
    timed("walk", "home", "Long walk", 2, "10:00", "12:30"),
    dict(id="holiday", calendar_id="home", title="New Year holiday", start="2027-01-01", end="2027-01-02",
         all_day=True),
    dict(id="sprint", calendar_id="team", title="Winter sprint", start="2026-12-29", end="2027-01-01",
         all_day=True),
] + [timed("busy%d" % i, "work", "Catch-up %d" % i, 30, "%02d:00" % (15 + i), "%02d:30" % (15 + i))
     for i in range(3)]

events = [] if sys.argv[1] == "empty" else EVENTS
print(json.dumps({"calendars": [dict(id=i, name=n, color=c, is_default=i == "work") for i, n, c in CALENDARS],
                  "events": events}))
