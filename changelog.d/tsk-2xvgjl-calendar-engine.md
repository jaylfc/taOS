### Added
- Calendar API under `/api/calendar/`: calendars and events for each person, stored in `data/calendar.db`. The Calendar app does not use it yet.
- Events can be moved to a new time or by a number of days, and a deleted event can be restored.
- Changes are announced on `/api/events/stream` as `calendar.event_created`, `calendar.event_updated` and `calendar.event_deleted`, with the id only.
- Agents have no access to a person's calendar; that needs its own permission later.
- `taosctl calendar` with `list`, `create`, `list-events`, `create-event`, `move`, `delete` and `seed-demo`.
