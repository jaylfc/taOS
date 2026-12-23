# Projects: Decisions tab

Read-only view of decisions for one project.

## Open the tab

```sh
taos-projects --project <project-id> --tab decisions
```

## What an agent can do

- Read project decisions through the same controller route the tab uses:
  - `GET /api/decisions?project_id=<project-id>&limit=200`
  - No `status` filter is used by this tab (it shows all statuses and orders them client-side).
- A registry JWT carrying `decisions_write` is accepted by `GET /api/decisions` and is resolved to only decisions the agent raised in projects it has `decisions_write` grants for. The response is the agent's own decisions, not the user's full inbox.
- Session/device callers follow the normal route behavior (user-scoped unless admin).

## Open the Decisions app for answering

- The native tab opens the Decisions app with:

```sh
taos-decisions --tab=pending
```

- Answering is done in the Decisions app, not by this tab.

## What is not available

- This tab has no write actions (no answer, no note, no withdraw).
- `GET /api/projects/{id}` (project row/header context) is a signed-in person route and refuses agent tokens.
- The tab does not expose agent-token auth controls; it uses the app's signed-in session.
