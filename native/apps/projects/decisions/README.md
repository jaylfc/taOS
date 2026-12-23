# Projects: Decisions tab

Read-only record of decisions for the selected project.

## What it does

- Lists project decisions from `GET /api/decisions?project_id=<id>&limit=200` (no status filter).
- Shows open decisions first, then answered, expired, superseded, and withdrawn.
- Displays question, who asked, when, the answer in words, and notes.
- Filters by state and by text (question, who asked, answer, notes).
- "Answer in Decisions" starts the Decisions app with `--tab=pending` through an injected launcher (tests replace it). This tab does not implement answering.
- Refreshes on activation and when decision-related events arrive on the shared OS event stream.
- Shows a notice when 200 rows are returned (older decisions may not be shown).

## Routes

- `GET /api/decisions?project_id=<id>&limit=200` (project-scoped list; no `status` query).
- Live updates via shared `/api/os/events` (kinds: `decision.answered`, `decision.note`, `decision.withdrawn`, `notification.added`, `events.lagged`).

## Keys and accessibility

- Full keyboard path: Tab reaches filter, search, refresh, list rows, and actions; Enter/Space opens a row; Esc clears the action error, closes the narrow detail view, or clears an active search; visible focus ring from the shared theme.
- Stable object names: `decisionsTab`, `decisionsStateFilter`, `decisionsSearch`, `decisionsRefresh`, `decisionsListView`, `decisionRow-<id>`, `decisionsDetailPane`, `decisionsOpenInApp`, `decisionsRetry`.
- Accessible names/roles on controls and list rows; status is announced by text, not colour alone.

## Parity

| Web (`desktop/src/apps/ProjectsApp/ProjectDecisions.tsx`) | Native | Note |
| --- | --- | --- |
| Project-scoped decision list | Yes | Same route, project_id filter. |
| Status, who asked, when, question, answer text | Yes | Answer rendered in words for single/multi/text values. |
| Answer in Decisions app | Yes | Launches `taos-decisions --tab=pending`; not reimplemented. |
| Loading / error / empty states | Yes | Plus refused and filter-empty states. |
| Status/text filter | Added | Native-only convenience; does not change data. |
| Notes shown | Yes | Shown in detail pane. |

## Limits

- No answering or note editing (by design; use Decisions app).
- Asks for 200 rows and shows a notice when the limit is reached.
- Agent token access follows the existing `/api/decisions` route rules (see agent manual page).
