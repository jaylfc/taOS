# Projects Activity Tab

## Route

`GET /api/projects/{id}/activity?limit=`

The activity route returns a list of activity items for a project. The `limit` query parameter controls how many entries are returned (starts at 20, steps up to 500).

- **Requires `limit >= 100`** for the activity tab to return data. Other tab plugins get a chance to answer when `limit < 100`.
- Returns `{ "items": [{id, project_id, actor_id, kind, payload, created_at}, ...] }`.
- Refused / offline / error responses are surfaced to the person as plain words with a "Try again" action.

## Body

`GET /api/projects/{id}/activity?limit=` has no request body. The `limit` query
parameter controls how many entries are returned (the engine starts at 20 and
steps up to 500, then stops at 500).

## Agent Path

`GET /api/projects/{id}/activity?limit=`

Session-only today. If a route refuses agent tokens, that is noted plainly; no additional scope is added here.

## Known limits

- Activity route requires `limit >= 100`; the fake declines `limit < 100` so other tab plugins get a chance.
- Engine starts at `limit=20`, steps up to `500` in defined steps.
- Scroll position is preserved on refetch because rows are grouped by day with stable separators.
- Unknown kinds are never shown as raw data or ids; they read as their name with dots turned into spaces.
