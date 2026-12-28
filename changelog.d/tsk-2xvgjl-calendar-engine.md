### Added
- Calendar API under `/api/calendar/`: each person's calendars and events, stored in `data/calendar.db`. It is what the Calendar apps and phone calendar sync will be built on; the Calendar app does not use it yet and there is no sync door yet.
- Timed events keep their time zone, all-day events are dates, and moving an event by days keeps its local time over a clock change.
- Repeating events (daily to yearly): a range shows each occurrence, and one occurrence can be changed, moved or deleted (and restored) without touching the others.
- Safe editing and sync: every write changes the event's `etag` (`If-Match` answers 412 when old), a version conflict answers 409, and `GET /api/calendar/changes` lists what changed since a number you kept, deletions included.
- Nothing is removed: deleted events, occurrences and calendars can be restored.
- `taosctl calendar` for the same actions from the command line. See `docs/agent-coordination.md` for routes, fields and error codes.
- Agents have no access to a person's calendar yet.

### Upgrade
- New dependencies: `icalendar`, `recurring-ical-events` (with `x-wr-timezone` and `tzdata`); the normal update installs them. `data/calendar.db` is created on first start; going back to an older release leaves the file unused and untouched.

### Fixed
- A request cancelled at the wrong moment no longer leaves a database store unable to write until restart.
