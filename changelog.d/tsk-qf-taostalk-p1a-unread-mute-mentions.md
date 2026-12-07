### Added

- taOStalk per-user unread and notifications: `/api/chat/unread` and mark-read now track each signed-in user's own read cursor instead of one shared cursor, and the unread response also reports per-channel mention counts and notification levels.

### Changed

- New per-channel notification levels (`all`, `mentions`, `muted`) via `GET/PUT /api/chat/channels/{id}/notification-level`, and connected chat sockets now receive lightweight `unread_tick` frames only for channels they can read.
