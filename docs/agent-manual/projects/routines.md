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

## Routes

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/api/projects/{project_id}/routines` | Session (owner/admin) | List routines |
| PATCH | `/api/projects/{project_id}/routines/{routine_id}` | Session (owner/admin) | Update routine (enabled) |
| POST | `/api/projects/{project_id}/routines/{routine_id}/trigger` | Session (owner/admin) | Run routine now |
| DELETE | `/api/projects/{project_id}/routines/{routine_id}` | Session (owner/admin) | Delete routine |
| POST | `/api/webhooks/routines/{token}` | Token in URL | Fire routine via webhook |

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

- Creating routines is not available via the native app; use the web UI or call the create
  endpoint directly if it exists (`POST /api/projects/{id}/routines`).
- Editing title, body, assignee, or cron expression is not available via the native app.
- The `api` trigger kind (manual only) has no schedule and no webhook token.
- Next run times shown in the UI are the controller's `next_fire`, written in the
  person's own local time; the app does not compute them. A routine with no next run
  reads "Not planned".
