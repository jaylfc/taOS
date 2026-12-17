### Added

- Native desktop dock: the dock is now split into four zones, each its own rounded glass pill by default. **System** holds the app menu, search, Overview (every window and desktop at once, through KWin's Overview) and Notifications, with a badge for unread notifications. **Pinned** holds the apps you keep in the dock. **Open** holds apps that are running but not pinned, followed by minimised windows. **Custom** holds a Downloads stack (its badge and tooltip show how many files there are and the newest one, and a click opens the folder) and, if you add it, a clock. Empty zones are not drawn.
- Three looks for the zones: Pills (the default), Dividers (one strip with a hairline between zones) and Gaps (one strip with a gap). Themes can choose their own look with the new `layout.dockZones` key; a choice of your own in Settings wins over the theme. Themes that draw the dock as cells keep their cells, with gaps between zones.
- The dock's own menu: right-click an empty part of the dock or the space between two pills (or press Ctrl+Menu while the dock has the keyboard) for Zones (a switch per zone), Zone style, Position, Size, Magnify icons, Hide automatically and Dock settings. The dock settings popover gains a Zone style choice and a switch per zone.
- Keyboard: after Super+D the arrow keys move through every item and cross from zone to zone; Ctrl with an arrow, or Page Up and Page Down, jumps to the next or previous zone; Home and End go to the ends; Enter or Space opens the item; Menu or Shift+F10 opens its menu; Escape leaves the dock. Every item has a spoken name that says what it does and what it shows ("Notifications, 3 unread", "Downloads, 4 items, newest report.pdf"), its zone as the description, and a stable id for agents and accessibility tools.
- Every action is reachable from the terminal and by agents: `taos-dock zones [--json]`, `taos-dock zone show|hide|move|add|remove`, `taos-dock set zoneStyle theme|pills|dividers|gaps`, `taos-dock set zones "system pinned -open custom"` (order and on/off in one line), `taos-dock activate <item>` (for example `system:search` or `custom:downloads`) and `taos-dock menu`.
- A dock with more items than its screen has room for now shrinks its icons until it fits, rather than running off the edge.

### Changed

- Right-clicking an app icon in the dock now shows only that app's options (its windows, window controls, New window, Pin or Unpin, Quit). The Dock settings entry that sat at the bottom of every app menu has moved to the dock's own menu and to Settings.
- If you have pinned the Notifications app, that icon is the bell: it shows the unread badge, and the System zone leaves out its own Notifications item so the dock never shows two bells.
- The app menu button is now the first item of the System zone, so it can be removed from the dock (`taos-dock zone remove system apps`, or Remove from Dock on its menu) and put back.

### Upgrading and rolling back

- Nothing to do: a `dock.json` without the new `zones` key shows the four zones with their default items, and the file is not rewritten until you change a zone. Your pinned apps, position, size and other settings are kept.
- To go back to the previous dock, reinstall the earlier `taos-dock` binary. It ignores the `zones` and `zoneStyle` keys, so nothing needs editing.

### Known limitations

- The notification badge needs the desktop's sign-in session; without one, the badge is hidden rather than showing zero. It refreshes every 30 seconds.
- Desktop only for now: the phone keeps its own home screen dock. A matching mobile layout is part of the mobile dock work.

### Still to come (later phases of the split dock)

- An edit mode to drag items between zones and rearrange zones by hand.
- A widget picker for the Custom zone, and more widgets.
- Folding extra items into an overflow menu when a dock is very long (today the icons shrink to fit).
- Different zones per screen.
- Window previews when hovering an app in the Open zone.
- Zones in the Workbench taskbar mode.
