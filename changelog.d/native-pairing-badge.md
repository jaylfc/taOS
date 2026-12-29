### Added

- Native desktop dock: the Decisions icon now shows how many things are waiting for you: questions, requests to pair a device, and agents asking for access or scopes, the same list as the Pending tab in Decisions.
  - The number goes away when they are answered anywhere: here, on the web, on a device or on another desktop. It follows the controller's event stream, with a check every 30 seconds as a fallback.
  - Screen readers and agents hear it in the icon's name ("Decisions, not running, 1 waiting"). When the controller cannot be asked, no number is shown rather than a zero.
  - It needs only the new `taos-dock`. It shows on the Decisions icon whether pinned or running; with Decisions neither pinned nor running there is no icon to carry it. The taskbar layout has no badge yet.
  - `TAOS_DOCK_NOTIFY_COUNT=off` turns it off together with the Notifications number.
