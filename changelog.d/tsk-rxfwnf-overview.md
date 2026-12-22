### Added

- **Overview tab landing screen**: Projects overview shows project name, description, lead, and member faces at a glance.
- **Count tiles**: Ready, In progress, Done counts come from the board engine; "Waiting for you" tile shows pending decisions from `/api/decisions?status=pending&project_id`.
- **Member faces**: Up to 5 member avatars shown; additional members summarized with a count.
- **Tile navigation**: Ready/In progress/Done tiles open the board; Waiting for you tile opens the Decisions tab (when ready) or falls back to board.
- **Refresh behavior**: Data refreshes every 30 seconds only when the tab is active; on return, a single refresh fires immediately. A failed refresh preserves the last good data and displays how old it is; one failing source does not hide the others.
- **No /community/snapshot**: The tab never calls `/community/snapshot`; it only queries `/api/decisions?status=pending&project_id` and `/api/projects/<id>`.
- **Phone layout**: Single column layout; tiles are two by two; detail opens as a page or bottom sheet with Back button; touch targets at least 44 px.
- **Landing tab**: When `ready: true` in TabInfo.qml, the overview becomes the landing tab via the shell's tab registry rule.
- **Agent routes**: GET `/api/projects/{id}` (session-only today) and GET `/api/decisions?status=pending&project_id=`. The fake returns `False` for every other path, so a greedy fake breaks other tabs.
