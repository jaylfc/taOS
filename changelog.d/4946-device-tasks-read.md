### Added

- A paired small device can show your tasks, read only:
  `GET /api/device/v1/tasks` lists open tasks and those done in the last day
  from your own projects, newest first, 50 per page. No task text, comments or
  files are sent.
- A new device right, `tasks:read`, off for every device including those paired
  earlier. Switch it per device while signed in with
  `PUT /api/devices/{device_id}/tasks-read`; there is no settings screen or
  pairing tick box for it yet.
- Known limit: taOS has no review step for tasks, so the `review` state is not
  sent.
