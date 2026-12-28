# Overview tab

## Glance

The Overview tab is the landing tab of a project. It shows the project header (name, description, lead, since when, up to five member faces and a count of the rest) and four count tiles: Ready, In progress, Done and Waiting for you.

- Ready, In progress and Done come from the board engine, after its filters. When the board has a filter on (search, Hide finished and so on), a line under the tiles says: "The board is filtered, so these numbers are too."
- Waiting for you is the number of pending decisions of this project, from `GET /api/decisions?status=pending&project_id=<id>`.
- A count that is not known yet reads "Unknown", never 0. The board counts are known once the board is ready; the waiting count once the decisions answer arrived.
- Pressing Ready, In progress or Done opens the Board. Pressing Waiting for you opens the Decisions tab when it is ready, and the Board while it is not.
- The layout is one tree: two columns on a wide window (900 px and wider), one column on a phone and in the middle width, with the tiles two by two.
- While the project loads and nothing is shown yet, placeholders (Skeleton) stand in for the header and tiles.
- When the project cannot be read at all, the page says "Could not load this project" with Try again, or "This project is not available" when access is refused. When a refresh fails after the project was loaded, the page stays and a line says "Last updated hh:mm. Could not refresh."
- When the decisions or the members cannot be loaded, a line says so in plain words ("The waiting count could not be loaded.", "The members could not be loaded."). The members already shown stay.
- The page refreshes every 30 seconds only while it is the tab on screen, and at once when it comes back.

## People

Who does the work, and what just happened, on the Overview tab.

- Who does the work is a table of claims and closes per person or agent. Names come from the project's members and `GET /api/agents/registry`: the signed-in person reads "You", a member the registry does not name "A project member", anyone else "Unknown member". An agent logged by handle and by id is one row. The counts are the last 500 board events, and the card says so. There is no chart. A count that has not arrived reads "Unknown", never 0.
- What just happened is the last 20 rows of the activity feed, in plain words (for example "taOS dev claimed Fix the login page"). A row about a card opens that card on the board, even when the board has not learned the title yet. Enter or Return opens it. On a phone that card is the full-screen board sheet, and Back closes it.
- The table is one Tab stop with the arrows inside; Tab reaches each row of the list and the actions, and the arrows move there too. The cards load only while the Overview tab is on screen.

Agent path. Both project routes are session only today: an agent token is refused, and this tab does not add a scope.

- `GET /api/projects/{id}/community/stats` returns `project_id`, `project_name`, `status_counts` and `leaderboard`. The leaderboard is claims and closes from the last 500 board events. Owner or admin session. Anyone else gets 404.
- `GET /api/projects/{id}/activity?limit=20` returns `{items: [...]}` of the latest events, newest first when the controller sorts them. Owner or admin session. Anyone else gets 404.
- `GET /api/projects/{id}/members` and `GET /api/agents/registry` supply the names (canonical id and handle to display name).

| Method | Path | Purpose | Agent tokens |
|--------|------|---------|-------------|
| GET | `/api/projects/{id}/community/stats` | Claims and closes for the people table | Refused |
| GET | `/api/projects/{id}/activity?limit=20` | The last 20 events, as sentences | Refused |

## Elements

The element grid is a placeholder with `ready: false` and is not shown yet. A later card fills it in.

## What an agent can do here

- The agent can read one project via `GET /api/projects/{id}`. This route is **session-only today**: it refuses agent tokens. Agents use the task routes their scopes allow (`project_tasks`).
- The agent can query pending decisions via `GET /api/decisions?status=pending&project_id=<id>`. This is the only decisions endpoint the Overview tab uses; `/community/snapshot` is not called.
- The members come from `GET /api/projects/{id}/members`, their names from `GET /api/agents/registry`.
- Launch flag `--tab overview` can be used to open the Overview tab directly on a project.

## What an agent cannot do here

- `/api/projects/{id}` with an agent token is refused: the person's session is required.
- `/community/snapshot` is not used by this tab; it would return thousands of cards and is intentionally excluded.

## Route reference

| Method | Path | Purpose | Agent tokens |
|--------|------|---------|-------------|
| GET | `/api/projects/{id}` | Load project details (name, description, lead, created_at) | Refused |
| GET | `/api/decisions?status=pending&project_id=<id>` | Count pending decisions for the overview | Supported |
| GET | `/api/projects/{id}/members` | Member faces in the header | See the Members tab |
