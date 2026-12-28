### Changed
- The native Agents app has the new look, on desktop and phone, with the same data as before. The list has a "+"
  button for a new agent (it opens the web app), a search box and one filter button. Each row has a round picture,
  the name, and the state and place in words, for example "Running on pixel"; the built-in taOS Agent is the first row.
- Filtering by state or device, "Group by device" and Refresh moved into the menu behind the filter button. The
  button is highlighted while a filter is on, its spoken name says which one, and the menu has "Clear filters".
  Device groups can now be closed. Keyboard: Ctrl+F or / for search, Ctrl+R or F5 to refresh, Up and Down in the
  list and in the menu, Return to choose, Escape to close. `taos-agents --filters` opens the menu at start.
- An agent's page starts with its picture, name and state, then Message and the lifecycle actions (Stop in the
  danger colour, with the same confirmation as before), then "Recent activity" with the time at the left, then the
  facts. Recent activity is in plain words, for example "Asked the model", and an agent in error or with a failed
  action says so in the danger colour. "Memory vectors" is now "Memory entries", "Framework" is "App" and "Device" is "Runs on".
- On a phone the list and an agent are one page each, with a Back button on the agent's page; the filter menu is
  a sheet from the bottom that a press outside closes, and Message has a line of its own.

### Removed
- The "Uptime: Not reported by the controller" line, which never had a value, and the "N deployed" count beside the
  list title (the menu's "All" line shows the count).
