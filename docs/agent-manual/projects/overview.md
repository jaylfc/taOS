# Overview tab

## What an agent can do here

- The agent can read one project via `GET /api/projects/{id}`. This route is **session-only today**: it refuses agent tokens. Agents use the task routes their scopes allow (`project_tasks`).
- The agent can query pending decisions via `GET /api/decisions?status=pending&project_id=<id>`. This is the only decisions endpoint the Overview tab uses; `/community/snapshot` is not called.
- Launch flag `--tab overview` can be used to open the Overview tab directly on a project.

## What an agent cannot do here

- `/api/projects/{id}` with an agent token is refused – the person's session is required.
- `/community/snapshot` is not used by this tab; it would return thousands of cards and is intentionally excluded.

## Route reference

| Method | Path | Purpose | Agent tokens |
|--------|------|---------|-------------|
| GET | `/api/projects/{id}` | Load project details (name, description, lead, created_at) | Refused |
| GET | `/api/decisions?status=pending&project_id=<id>` | Count pending decisions for the overview | Supported |
