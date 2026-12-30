### Added
- Calendar (web): day, week and month views of the events kept on your controller, the same ones the
  native app and `taosctl calendar` see. On a phone, a week strip and the picked day's list.
- Make, edit, delete (with Undo), move to next week, and drag to move or resize in quarter hours.
  Repeating events ask "Only this one" or "All of them". Right-click or long press for an event's actions.
- Keys: 1 Day, 2 Week, 3 Month, T today, Left and Right back and forward, N new event, Ctrl+Z undo,
  Escape close. On an event: Enter details, Alt+arrows move, Alt+Shift+Up and Down resize, Delete removes.
- Changes made on another device or by a program show up by themselves.

### Changed
- The app is no longer only a month date picker; the small month with its arrows and day picking is in
  the side column. While today is picked, the side list shows tomorrow (today is in the grid).

### Upgrade notes
- Nothing to do. The old web app stored no events, so there is nothing to move over. Events typed into
  Assistant Studio stay in Assistant Studio.

### Known limits
- Calendars cannot be renamed, recoloured or deleted here yet, and there is no search.
- A repeating event has no "this and later ones". Which calendars are switched off is remembered per browser.
- Agents have no calendar permission yet.
