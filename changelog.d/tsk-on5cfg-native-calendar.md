### Added

- **Native Calendar app** (`taos-calendar`, "Calendar" in the launcher). Day, week (the default) and month
  views of your calendars, a small month, calendar switches and tomorrow's list. Create, edit, delete with
  Undo, move to next week, and drag to move or resize in 15 minute steps. Repeating events ask "Only this
  one" or "All of them". If someone else changed an event first, the app says so, shows the new state and
  keeps what you typed. Changes made elsewhere appear by themselves. Under 720 px wide it becomes a phone
  layout with a week strip, a day list and sheets.
  - Why: the web Calendar is only a date picker; the controller has had a full calendar engine without a
    native face.
  - Keys: 1 Day, 2 Week, 3 Month, T Today, Left and Right back and forward, N or Ctrl+N new event, Ctrl+Z
    undo, Escape close or cancel a drag; on an event Enter opens it, Alt+arrows move it, Alt+Shift+Up and
    Down resize it, Delete removes it. Links: `taos-calendar --view month --date 2026-12-31`, `--event <id>`,
    `--new`.
  - For programs: the `calendar.*` operations of the native client call the same controller routes. Agent
    tokens are refused by the controller.
  - Upgrade: nothing to do; it is installed with the other native apps. A new account gets a calendar called
    "Calendar" with its first event.
  - Limits: no "this and later ones" for repeating events, calendars cannot be renamed or recoloured here,
    and there is no "Email attendees" because no native mail app exists yet. See
    `native/apps/PARITY-calendar.md`.
