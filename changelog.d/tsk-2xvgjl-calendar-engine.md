### Added
- Calendar Engine API with SQLite backend (`data/calendar.db`) for unified calendar management across native Qt and web views
- REST endpoints: `GET/POST /api/calendar/calendars`, `GET /api/calendar/events`, `POST /api/calendar/events`, `PATCH /api/calendar/events/{id}`, `POST /api/calendar/events/{id}/move`, `DELETE /api/calendar/events/{id}`, `POST /api/calendar/events/{id}/restore`
- Live SSE event emission (`calendar.event_created`, `calendar.event_updated`, `calendar.event_deleted`) on `/api/events/stream` per Live Surface Law
- Multi-user account-scoped isolation with timezone-safe ISO date range queries
- Soft-delete with Undo support for events
- One-click "Move to Next Week" via `shift_days=7` parameter
- CLI parity: `taosctl calendar list|create|list-events|create-event|move|delete|seed-demo`
- Full test coverage for store, routes, and CLI
