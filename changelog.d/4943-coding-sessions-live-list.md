### Added

- Coding sessions, step 1: a paired device can list the CLI coding sessions
  running on your own machines and follow changes to the list (read only: no
  session text, no answers, no control). Routes:
  `GET /api/device/v1/coding-sessions` and `coding_session*` frames on
  `GET /api/device/v1/events`. An admin sees only their own sessions.
- Each machine reports through its own collector credential: create it while
  signed in (`POST /api/coding-sessions/collector/credentials`), approve the
  machine, and revoke it at any time, which removes its rows at once. The
  credential is shown once, stored hashed and works on the sync route only.
- A new device right, `sessions:read`, off for every device including those
  paired earlier. Switch it per device with
  `PUT /api/devices/{device_id}/sessions-read`. Embedded devices read over the
  device TLS listener only.
- Upgrade: two new tables are added to `coding_sessions.db` on start; existing
  records are untouched. Nothing to do; an older release ignores the tables.
- Known limits: there is no switch on screen for the `sessions:read` right yet,
  the collector is started by hand (it is not installed or run as a service for
  you), and a row's `agent_id` is always empty.
- Limits per person: 500 sessions across machines, 20 collector credentials,
  600 syncs and 120 list reads a minute. Removing a person removes their rows
  and revokes their collector credentials.
- Switching the right off stops coding session data at once, also between two updates on an open connection; switching it on again sends the full list.
