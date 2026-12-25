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
| People and recent activity | Placeholder | Later cards |

## People

`PeopleCard.qml` and `RecentCard.qml` are placeholders with `ready: false`. They load only when they say ready.

## Elements

`ElementGrid.qml`: shows cards per element with name, kind, owner, open and total cards, and last change. Kinds are generic, code, website, design, docs, marketing, business; an unknown kind reads as Element. One column on phone and mid width, two columns on desktop. Clicking an element emits `elementChosen(id)` - does nothing visible until NP-23b.

`NewElement.qml`: dialog to add a new element with name, short name, kind, owner (a project member or nobody), and description. A refusal from the controller is shown in plain words.

`elements.cmake`: registers the QML files and the `ElementsEngine` C++ type.

Routes: `GET /api/projects/{id}/elements` lists elements, `POST /api/projects/{id}/elements` creates, `PATCH /api/projects/{id}/elements/{element_id}` updates, `POST /api/projects/{id}/elements/{element_id}/archive` archives. Owner-gated exactly like the member routes: session owner/admin via `_get_owned_project`, with existence-hiding 404. External agent tokens get no new mutation surface in v1.

| Web feature | Native state | Note |
|-------------|--------------|------|
| Element cards on overview | Done | Name, kind, owner, task counts, last change |
| Add element | Done | Name, slug, type, owner, description |
| Rename element | Done | Via PATCH route |
| Archive element | Done | Keeps label, marks archived, no permanent delete |

## People

`PeopleCard.qml` and `RecentCard.qml` are placeholders with `ready: false`. They load only when they say ready.
