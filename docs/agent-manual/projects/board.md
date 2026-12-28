# Projects Board: Agent Guide

The native Projects app exposes a Kanban/Lanes/Phone board. An agent can read and write cards via the same HTTP API the app uses.

## Read tasks (open and claimed)

```
GET /api/projects/{project_id}/tasks?status=open,claimed
```

Returns a JSON array of task objects. Each task has:

```json
{
  "id": "tsk-abc123",
  "project_id": "prj-xyz",
  "title": "Fix the login flow",
  "body": "Details...",
  "status": "open",          // "open" | "claimed" | "closed" | "quarantined" | "parked"
  "priority": 2,             // 0=Normal, 1=Medium, 2=High, 3=Urgent
  "labels": ["ui", "bug"],
  "assignee_id": "user-1",
  "claimed_by": "user-2",    // only when status=claimed
  "created_at": 1764000000.0,
  "updated_at": 1764000000.0,
  "claimed_at": 1764000000.0,
  "closed_at": 0,
  "strike_count": 0
}
```

To also include closed tasks (Done column), omit the `status` query or use `status=open,claimed,closed`.

## Hide finished (client-side)

The native app supports a **Hide finished** filter that removes `closed` cards from all views. The controller does not yet support a server-side `hide_finished` parameter. To start the app with this filter on, launch with:

```
taos-projects --project <id> --hide-finished
```

Or toggle it at runtime via the filter panel (desktop) or filter sheet (phone). The setting is remembered per project.

## Write actions (optimistic, then confirmed)

All mutating actions are sent to the controller. The app applies them optimistically first (the card moves immediately), then rolls back on refusal.

| Action | Endpoint | Body | Notes |
|--------|----------|------|-------|
| Claim | `POST /api/projects/{pid}/tasks/{id}/claim` | `{"actor": "agent-name"}` | Moves Ready → In progress |
| Release | `POST /api/projects/{pid}/tasks/{id}/release` | `{"actor": "holder-id", "force": false}` | Moves In progress → Ready |
| Close | `POST /api/projects/{pid}/tasks/{id}/close` | `{"actor": "agent-name"}` | Moves In progress → Done |
| Reopen | `POST /api/projects/{pid}/tasks/{id}/reopen` | `{"actor": "agent-name"}` | Moves Done → Ready |
| Update | `PATCH /api/projects/{pid}/tasks/{id}` | `{"title": "...", "priority": 2, "labels": ["a","b"]}` | Partial update |
| Create | `POST /api/projects/{pid}/tasks` | `{"title": "...", "body": "...", "priority": 1, "labels": ["x"]}` | Returns the new task |

Refusals come as HTTP 409 (conflict), 403 (forbidden), 404 (not found), 422 (validation), or 401 (unauthenticated). The response body contains an `error` string in plain words.

## Agent tokens

Agent tokens are accepted on all the above routes. If a route refuses an agent token, it returns 401/403 with a user-facing message (e.g. "Sign in again to change cards" or "You are not allowed to do that on this project"). No additional scope is required or added here.

## Live events

The app opens an SSE stream at:

```
GET /api/projects/{project_id}/events
```

Event kinds: `task.created`, `task.claimed`, `task.released`, `task.closed`, `task.reopened`, `task.updated`, `task.quarantined`, `task.unquarantined`, `task.parked`, `comment.added`, `checklist.item.*`, `relationship.added`. An agent can listen to this stream to react to changes in real time.

## Launch flags for agents

When launching the native app from an agent context, you can pass:

```
--project <id>           # project to open
--card <id>              # card to select
--view kanban|lanes      # initial view
--group assignee|parent|label|priority
--search <text>          # initial search
--label <id>             # toggle label filter
--priority <n>           # toggle priority filter
--hide-finished          # start with Hide finished on
--menu <id>              # open move menu for a card
--tray                   # open Needs attention tray
--new                    # open New card dialog
--filters                # open filter panel/sheet
```

The `--hide-finished` flag sets the `hideFinished` filter at launch, for this start only; it is not saved. The choice made with the switch is remembered per project and survives restarts.
