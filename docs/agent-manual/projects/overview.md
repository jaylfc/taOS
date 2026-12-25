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

The People card is a placeholder with `ready: false` and is not shown yet. A later card fills it in.

## Elements

`ElementGrid.qml`: shows cards per element with name, kind, owner, open and total cards, and last change. Kinds are generic, code, website, design, docs, marketing, business; an unknown kind reads as Element. One column on phone and mid width, two columns on desktop. Choosing an element emits `elementChosen(id)` - does nothing visible until NP-23b.

`NewElement.qml`: dialog to add a new element with name, short name, kind, owner (a project member or nobody), and description. A refusal from the controller is shown in plain words.

Routes under `/api/projects/{id}/elements`:
- `GET`: List elements of a project (owner-gated)
- `POST`: Create a new element (name, short name, kind, owner, description) - owner-gated
- `PATCH`: Update an element's name, type, description, assignee - owner-gated
- `POST /archive`: Archive an element - keeps its label, no permanent delete - owner-gated

An agent token is refused for all mutation routes (`POST`, `PATCH`, `archive`); only `GET` list is available to agents with the appropriate scope.

| Web feature | Native state | Note |
|-------------|--------------|------|
| Element cards on overview | Done | Name, kind, owner, task counts, last change |
| Add element | Done | Name, slug, type, owner, description |
| Rename element | Done | Via PATCH route |
| Archive element | Done | Keeps label, marks archived, no permanent delete |

## What an agent can do here

- The agent can read one project via `GET /api/projects/{id}`. This route is **session-only today**: it refuses agent tokens. Agents use the task routes their scopes allow (`project_tasks`).
- The agent can query pending decisions via `GET /api/decisions?status=pending&project_id=<id>`. This is the only decisions endpoint the Overview tab uses; `/community/snapshot` is not called.
- The agent can list elements via `GET /api/projects/{id}/elements` (read-only). Mutation routes (`POST`, `PATCH`, `archive`) refuse agent tokens.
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
