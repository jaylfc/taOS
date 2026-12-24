# Projects: Routines tab

The project's scheduled routines. Each routine fires on a cron schedule, an inbound webhook, or a
manual/API trigger, auto-creating a task on this project's board and best-effort waking the
assignee agent.

## What it shows

- **Title** — the routine's name
- **Trigger kind** — badge: Schedule (cron), Webhook, or API/manual
- **Schedule in words** — common cron presets become phrases like "Every day at 03:00 (UTC)";
  unknown patterns show as "Custom schedule" with the raw expression
- **Assignee** — the agent or person the task is assigned to (if any)
- **Last run / Next run** — relative times (cron routines only); next run computed in the
  person's local time, schedule interpreted in UTC
- **Enabled switch** — toggle the routine on/off (owner/admin only)
- **Run now** — manual trigger; shows a busy spinner while the request is in flight; no second
  run while one is on its way
- **Delete** — two-step: first click shows "Cancel / Delete", second confirms; webhook
  routines warn that the address stops working

## Webhook routines

When `trigger_kind` is `webhook`, the row shows a **Copy address** field with the full webhook
URL: `<controller address>/api/webhooks/routines/<webhook_token>`. The token is a high-entropy
opaque secret. It is held in the routine data but never written to logs or exposed in accessible
names until the person uses the Copy button.

## Routes

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/projects/{id}/routines` | List routines for the project |
| PATCH | `/api/projects/{id}/routines/{rid}` | Update a routine (enabled flag) |
| POST | `/api/projects/{id}/routines/{rid}/trigger` | Run a routine now |
| DELETE | `/api/projects/{id}/routines/{rid}` | Delete a routine |
| POST | `/api/webhooks/routines/{token}` | Inbound webhook trigger (no session auth) |

All project-scoped routes require the caller to own the project or be an admin
(`require_owner_or_admin`). The webhook endpoint authenticates solely by the
opaque token in the URL; unknown or disabled tokens return 404 without
distinguishing the reason.

## Parity table

| Web feature | Native state | Note |
|-------------|--------------|------|
| List routines | ✅ | Skeleton while loading, empty state when none |
| Toggle enabled | ✅ | Switch rolls back on refusal |
| Run now | ✅ | Busy state, no double-fire |
| Delete with confirm | ✅ | Two-step, webhook warns address stops |
| Webhook URL copy | ✅ | Token hidden until copy, never logged |
| Schedule in words | ✅ | Common presets → phrases, UTC label; custom marked |
| Next run in local time | ✅ | Schedule in UTC, display in local |
| Keyboard accessible | ✅ | Tab, arrows, Enter, Esc, focus ring |
| Themed | ✅ | All colours from Look |
| Phone layout | ✅ | One column, 44 px touch targets |
| Dark/light themes | ✅ | Follows TaosStyle |
| Live theme switch | ✅ | No restart needed |

## Keys

- `Ctrl+PageUp` / `Ctrl+PageDown` — move between tabs
- `Ctrl+7` — jump to Routines tab (order 70)
- `Tab` / `Shift+Tab` — navigate rows and controls
- `Enter` / `Space` — activate buttons, toggles
- `Esc` — close dialogs, go back

## Phone differences

- Single column layout
- Routines tab in the horizontal scrolling tab strip
- Touch targets at least 44 px
- No sideways page scroll
- Delete confirm and webhook URL fit in the column

## Known limits

- Creating new routines is not supported in the native app (web only)
- Editing routine title, body, assignee, or cron expression is not supported (web only)
- The `api` trigger kind shows no schedule and no last/next run
- Next-fire computation in the UI covers common patterns only; the controller is authoritative
- Agent tokens (webhook) are not accepted by the project-scoped routes; the webhook endpoint
  uses a separate token in the URL and is not gated by session scopes

## Engine

Logic is in `src/routinesengine.cpp` (C++ `RoutinesEngine`), QML only presents.
`src/cronwords.cpp` converts cron expressions to words and computes next-fire times for display.

## Tests

`tests/tst_projects_routines.cpp` runs against `tests/fake_routines.py` (mirrors the controller
routes). Test cases:
- `presets_read_as_words_and_others_as_custom`
- `a_refused_switch_rolls_back`
- `run_now_sends_once`
- `delete_only_after_confirm`
- `the_token_is_not_in_accessible_names_or_logs_until_shown`

## Screenshots

Run `native/apps/projects/tests/shots.sh "$B" <out> tab routines` for desktop (1280x820,
1920x1080, 3840x1200), mid (800x900), phone (390x844), dark and light, plus theme variants.
