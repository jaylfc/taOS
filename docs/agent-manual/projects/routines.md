# Agent manual: Projects > Routines

## What an agent can do here

An agent with a session token (cookie auth) can manage routines on projects it owns or administers.
The routes are gated by `require_owner_or_admin`: the agent must be the project owner or have
`is_admin: true`. An agent that is only a member (not lead, not admin) cannot read or change
routines.

Webhook triggers (`POST /api/webhooks/routines/{token}`) are **not** session-authenticated. They
authenticate solely by the opaque token embedded in the URL. An agent that knows a routine's
webhook token can fire it without any session. The token is a high-entropy secret; treat it like
a password.

## Creating a routine (agent workflow)

1. `POST /api/projects/{project_id}/routines` with body containing title, trigger_kind,
   cron_expr (for cron), enabled, assignee_id, body_template.
2. For cron routines, the cron_expr must be valid (the route validates it).
3. For webhook routines, a webhook token is generated and the response includes the full
   webhook URL.
4. The routine appears in the project's routines list.

### Request body

| Field | Required | Description |
|-------|----------|-------------|
| `title` | yes | The routine's name |
| `body_template` | no | Optional description/body |
| `assignee_id` | no | The agent or person the task is assigned to |
| `trigger_kind` | yes | "cron", "webhook", or "api" |
| `cron_expr` | required if trigger_kind="cron" | Five-field cron expression |
| `enabled` | no | Whether the routine is initially enabled (default: true) |

## Routes

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/api/projects/{project_id}/routines` | Session (owner/admin) | List routines |
| POST | `/api/projects/{project_id}/routines` | Session (owner/admin) | Create a new routine |
| PATCH | `/api/projects/{project_id}/routines/{routine_id}` | Session (owner/admin) | Update routine (changed fields only) |
| POST | `/api/projects/{project_id}/routines/{routine_id}/trigger` | Session (owner/admin) | Run routine now |
| DELETE | `/api/projects/{project_id}/routines/{routine_id}` | Session (owner/admin) | Delete routine |
| POST | `/api/webhooks/routines/{token}` | Token in URL | Fire routine via webhook |

### Create routine (POST)

```
POST /api/projects/prj-taos/routines
Content-Type: application/json
{
  "title": "My routine",
  "body_template": "Run the task",
  "assignee_id": "ag-7f3a21",
  "trigger_kind": "cron",
  "cron_expr": "0 3 * * *",
  "enabled": true
}
```

Response: the created routine object (same shape as list item). A webhook token is generated
automatically for webhook routines.

### Update routine (PATCH)

```
PATCH /api/projects/prj-taos/routines/rtn-1a2b3c
Content-Type: application/json
{"title": "Updated title", "enabled": false}
```

Only fields present in the body are sent; empty values are dropped. The `trigger_kind`
cannot be changed once a routine is created - the route will refuse such an attempt.

Response: the updated routine object.

## Request / Response bodies

### List routines
```
GET /api/projects/prj-taos/routines
```
Response:
```json
{
  "items": [
    {
      "id": "rtn-1a2b3c",
      "project_id": "prj-taos",
      "title": "Daily build",
      "body_template": "Run the nightly build",
      "assignee_id": "ag-7f3a21",
      "trigger_kind": "cron",
      "cron_expr": "0 3 * * *",
      "webhook_token": null,
      "enabled": true,
      "last_fired": 1700000000.0,
      "next_fire": 1700003600.0,
      "created_by": "usr_1",
      "created_at": 1699000000.0,
      "updated_at": 1699996400.0
    }
  ]
}
```

### Update routine (enabled only in native)
```
PATCH /api/projects/prj-taos/routines/rtn-1a2b3c
Content-Type: application/json
{"enabled": false}
```
Response: the updated routine object (same shape as list item).

### Trigger routine (run now)
```
POST /api/projects/prj-taos/routines/rtn-1a2b3c/trigger
```
Response:
```json
{
  "ok": true,
  "task": {
    "id": "tsk-abc123",
    "project_id": "prj-taos",
    "title": "Daily build",
    "body": "Run the nightly build",
    "status": "open",
    "assignee_id": "ag-7f3a21",
    "created_by": "usr_1",
    "created_at": 1700003600.0,
    "updated_at": 1700003600.0
  }
}
```

### Delete routine
```
DELETE /api/projects/prj-taos/routines/rtn-1a2b3c
```
Response: `{"ok": true}`

### Webhook trigger
```
POST /api/webhooks/routines/whk_abcdef1234567890abcdef1234567890abcd
```
No session cookie, no CSRF token. Authenticated by the token in the path.
Response: same as trigger routine (`{"ok": true, "task": {...}}`).

Rate limited per token: burst of 5, then 0.1/sec refill. Returns 429 with `Retry-After` when limited.

## What refuses agent tokens

- The project-scoped routes (`/api/projects/{id}/routines*`) **require a session cookie** and
  the `require_owner_or_admin` gate. An agent token (Bearer) is **not accepted**: these routes
  only work with the browser's cookie session. An agent cannot use its personal access token to
  list or manage routines here.

- The webhook route (`/api/webhooks/routines/{token}`) **does not accept session cookies or
  agent tokens**. It only accepts the opaque token in the URL path. An agent that wants to fire
  a routine via webhook must have the webhook URL (which contains the token).

## Launch flags

None specific to routines. The Projects app opens on the Routines tab with:
```
taos-projects --project prj-taos --tab routines
```

## Data the agent sees

An agent that owns/administers the project sees all routine fields including `webhook_token`.
The token is a secret: the native UI hides it until the person explicitly copies the webhook
URL. An agent reading the JSON directly receives the token; it must not log it.

An agent that is only a member gets 404 on all project-scoped routine routes (existence-hiding).

## Agent workflow example

1. Agent signs in with session cookie (via `POST /auth/login`).
2. `GET /api/projects/prj-taos/routines` → list routines.
3. To disable a routine: `PATCH /api/projects/prj-taos/routines/rtn-1a2b3c {"enabled": false}`.
4. To run a routine now: `POST /api/projects/prj-taos/routines/rtn-1a2b3c/trigger`.
5. To delete: `DELETE /api/projects/prj-taos/routines/rtn-1a2b3c`.

For webhook firing (no session):
1. Get the webhook URL from the routine (the native UI shows it for webhook routines).
2. `POST /api/webhooks/routines/{token}`: the token is the last path segment.

## Known limits for agents

- Editing title, body, assignee, or cron expression is not available via the native app UI
  (use the PATCH endpoint directly if needed).
- The `api` trigger kind (manual only) has no schedule and no webhook token.
- Next run times shown in the UI are the controller's `next_fire`, written in the
  person's own local time; the app does not compute them. A routine with no next run
  reads "Not planned".
- The project-scoped routes (`/api/projects/{id}/routines*`) **require a session cookie** and
  the `require_owner_or_admin` gate. An agent token (Bearer) is **not accepted**: these routes
  only work with the browser's cookie session. An agent cannot use its personal access token to
  list or manage routines here.
- The webhook route (`/api/webhooks/routines/{token}`) **does not accept session cookies or
  agent tokens**. It only accepts the opaque token in the URL path. An agent that wants to fire
  a routine via webhook must have the webhook URL (which contains the token).
