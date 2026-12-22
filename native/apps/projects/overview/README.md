# Projects: Overview tab

The Overview tab shows the project at a glance: what waits for you, how work moves, and what just happened.

## Routes

| Method | Path | Purpose | Notes |
|--------|------|---------|-------|
| GET | `/api/projects/{id}` | Load project details | Session-only today; refuses agent tokens |
| GET | `/api/decisions?status=pending&project_id=<id>` | Count pending decisions for "Waiting for you" tile | Scoped to this project |

## Keys

- **Refresh**: Every 30 seconds while active; also once on return from inactive.
- **Tile activation**: Ready/In progress/Done → board; Waiting for you → decisions (when ready) or board fallback.
- **Landing**: When `TabInfo.qml` has `ready: true`, the tab becomes the landing tab via the shell's registry.

## Parity table

| Web feature | Native state | Note |
|-------------|-------------|------|
| Pending decisions count | Via `/api/decisions?status=pending&project_id` | Does not call `/community/snapshot` |
| Member faces (up to 5) | Shown in project header | No "online" badge |
| Board counts (ready/in progress/done) | From board engine | Independent of decisions request |

## Known limits

- `/community/snapshot` is never called (would return thousands of cards).
- Member list does not indicate online status.
- Refresh only while tab `active` is true; one immediate refresh on return.
- One failing source does not hide counts from other sources.
