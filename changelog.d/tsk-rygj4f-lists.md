### Added

- Projects gain a Lists tab in the native app: a rail of the project's lists with how many entries are still open, the entries of the chosen list in their stored order with a done box, and a quick add that keeps the focus so several entries can be typed in a row.
- Lists tab: New list makes a list from a name typed in the rail; Delete list asks first and names the list and how many entries go with it; removing an entry asks first too.
- Lists tab: an added entry and a tick show at once and roll back with a plain message when the controller refuses; a refresh that fails keeps the rows on screen and says so in one line.
- Lists tab keys: Ctrl+N starts a new entry, Enter in the quick add adds it, Up and Down move through lists and entries, Space ticks the focused entry, Delete asks before removing, Esc closes a confirm or goes back, and F5 refreshes. There is no live stream for lists, so changes made elsewhere show on the next refresh.
- Lists tab on a phone: the rail is the first page and a list opens as the second page with Back; touch targets are at least 44 px.
- Agents can read and change lists through the `/api/projects/{id}/lists` routes with a token holding the `project_lists` scope for that project; see docs/agent-manual/projects/lists.md.
- Known limits: entry status, category, the original text, renaming a list and reordering entries are not in the native tab yet.
- Lists tab: Space ticks the focused entry and the keyboard stays on that row. An entry added while the entries are still loading keeps the rows that arrive after it, and a refresh answered after a tick does not undo the tick.
