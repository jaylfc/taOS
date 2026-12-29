# Projects: Overview tab

The Overview tab is the landing tab of a project. It shows what is going on at a glance.

## Glance

- `OverviewTab.qml`: one tree for every width. Header, stale and error lines, the four tiles, then the three placeholder loaders, each once. A `GridLayout` (`overviewGrid`) has two columns on a wide window (`!narrow && !mid`) and one column on a phone and in the middle width. The right column takes room only once one of its parts is ready, and the page is never wider than 1440.
- Names of the lead and the members come from `GET /api/agents/registry`, as in the Members panel; an id is never shown.
- `ProjectHeader.qml`: name, description, lead, since when, up to five member faces, then a count.
- `StatTile.qml`: one count tile that acts as a button. An unknown count reads "Unknown".
- `src/overviewengine.*`: loads the project, the pending decisions and the members. Errors are plain sentences; the controller's words are never shown. A failed refresh keeps what was loaded. A failed members request keeps the old members and is counted in `countsError`.
- Tiles: Ready, In progress and Done read the board engine's counts and are known only when the board is ready. They open the Board. Waiting for you opens Decisions when `decisions/TabInfo.qml` says ready, else the Board.
- When the board has filters on, the line "The board is filtered, so these numbers are too." shows under the tiles.
- Routes: `GET /api/projects/{id}`, `GET /api/decisions?status=pending&project_id=<id>`, `GET /api/projects/{id}/members`, `GET /api/agents/registry`. Never `/community/snapshot`.
- Keys: Tab reaches the tiles, Enter, Return or Space opens the tile's tab.
- Tests: `tests/tst_projects_overview.cpp` against `tests/fake_overview.py`, which answers only `/api/decisions` with both `status=pending` and `project_id`, and `/api/projects/<id>/community/stats`.

| Web feature | Native state | Note |
|-------------|--------------|------|
| Community header (name, description, lead, members) | Done | No online badge |
| Board counts | Done | From the board engine, after its filters |
| Waiting for you | Done | Pending decisions of the project |
| People and recent activity | Done | Table of claims and closes, and the last 20 events in plain words |

## People

Who does the work, and what just happened. `PeopleCard.qml` is the table. `RecentCard.qml` is the list. Both say `ready: true`, so the Overview page shows them. `src/overviewpeople.*` does the asking and the sentences. The QML only presents.

- Who does the work: one row per person or agent, columns Person, Claims, Closes. No chart. The caption is "From the last 500 board events." Names come from the project's members and `GET /api/agents/registry`, through `activity/src/peoplenames.*`, the same as on the Activity tab: the signed-in person reads "You", a member the registry does not name reads "A project member", anyone else "Unknown member", never the id. An agent logged by handle and by id is one row. A names answer that fails keeps the last good names of the project. A count that has not arrived reads "Unknown", never 0.
- What just happened: the last 20 rows of the activity route, newest first, as a sentence from `activitywords` with the card title when the board knows it ("a card" when it does not). Example: "taOS dev claimed Fix the login page". A row about a card opens that card on the board, even when the board has not learned the title yet. Enter or Return opens it. A row that is not a card does not.
- Keys: the table is one Tab stop and the arrows move inside it; Tab reaches each row of the list and the actions, and the arrows move there too. Enter opens a card row. Escape is left for the page. The focus ring is Look.focusRing.
- States: Skeleton while loading, EmptyState with "Open the board" when there is nothing, a plain refusal with no retry, and "Try again" when the request fails. The cards are created only while the Overview tab is on screen, and a late answer for the previous project is dropped.
- Phone: one column, rows at least 44 px, no sideways scroll. The card opens as the board's full-screen sheet, and Back closes it.
- Routes: `GET /api/projects/{id}/community/stats`, `GET /api/projects/{id}/activity?limit=20`, `GET /api/projects/{id}/members`, `GET /api/agents/registry`. Both project routes are session only today. An agent token is refused. This tab does not add a scope, and it never calls `/community/snapshot`.

| Web feature | Native state | Note |
|-------------|--------------|------|
| Leaderboard of claims and closes | Done | A table of names, not a chart, and not ids. Last 500 board events. |
| Latest activity on the overview | Done | Last 20 rows, plain words. A card row opens the card. |

## Elements

`ElementGrid.qml` is a placeholder with `ready: false`. It loads only when it says ready.
