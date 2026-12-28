### Added
- Calendar API under `/api/calendar/`: each person's calendars and events, stored in `data/calendar.db` (created on the first start). Timed events keep their time zone, all-day events are dates, and moving by days keeps the local time over a clock change. A write over a newer version is refused (409). Nothing is removed: deleted events and calendars can be restored. The Calendar app does not use this yet.
- `taosctl calendar` commands for the same actions.
- Agents have no access to a person's calendar yet.

### Fixed
- A request cancelled at the wrong moment no longer leaves a database store unable to write until restart.
