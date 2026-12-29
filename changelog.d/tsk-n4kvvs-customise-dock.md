### Added

- Customise the dock (native desktop): one screen to add, remove and move the dock's sections and to set its look. Open it from the dock menu ("Customise the dock"), from Settings > Dock, or with `taos-dock customise`. Drag sections on the dock itself, press minus to take one away, click or drag a card to add one. Keyboard: Tab goes through the sections, arrows move, Delete removes, Escape closes, with screen reader names and announcements. Reset asks first and can be undone; pinned apps and the app launcher are never removed. Agents and terminals use `taos-dock sections` and `taos-dock section add|remove|move|reset|undo`.

### Changed

- The old dock settings panel is gone; each of its choices is on the new screen.
- Upgrade: an existing `dock.json` looks the same and is not rewritten until you change something. The first change adds a `sections` list (order only) and draws each section as its own island.
- Limitation: on a very narrow screen with every section on, the ends of the dock are cut off while customising; the keyboard and the command line still reach them.
