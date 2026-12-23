# Projects Activity Tab

## Route

`GET /api/projects/{id}/activity?limit=`

The activity route returns a list of activity items for a project. The `limit` query parameter controls how many entries are returned (starts at 20, steps up to 500).

- **Requires `limit >= 100`** for the activity tab to return data. Other tab plugins get a chance to answer when `limit < 100`.
- Returns `{ "items": [{id, project_id, actor_id, kind, payload, created_at}, ...] }`.
- Refused / offline / error responses are surfaced to the person as plain words with a "Try again" action.

## Body

The Activity tab shows a project's history in plain words, grouped by day, newest first.

**Features:**
- **Grouped by day**: entries are grouped by local day, newest day first, with day headers like "Dec 23".
- **Glyph per kind**: each activity kind has a glyph (task → check, project → folder, member → user, …).
- **Plain words**: every controller-logged kind maps to a plain word via `activitywords`; unknown kinds have dots turned into spaces (`foo.bar` → `foo bar`), never raw JSON or ids.
- **Filter by person**: combobox in the toolbar.
- **Filter by kind**: combobox in the toolbar.
- **Load more**: starts at limit=20, steps through 50→100→250→500. When 500 is reached, "No more activity -- reached the limit of 500" is shown.
- **Refetch on board events**: engine polls at 2-second intervals while `active`; scroll position is preserved on refetch because rows are grouped by day with stable separators.
- **Active gating**: the engine does no work while `active` is false (another tab is showing).

**Activity kinds (mapped to plain words):**
- `project.created` → "Project created"
- `project.updated` → "Project updated"
- `project.settings.updated` → "Project settings updated"
- `project.archived` → "Project archived"
- `project.deleted` → "Project deleted"
- `member.added` → "Member added"
- `member.removed` → "Member removed"
- `member.grants_revoked` → "Member grants revoked"
- `project.lead_changed` → "Project lead changed"
- `task.created` → "Task created"
- `task.claimed` → "Task claimed"
- `task.claimable` → "Task marked claimable"
- `task.closed` → "Task closed"
- `task.qmd_index_failed` → "Task indexing failed"
- `task.reopened` → "Task reopened"
- `task.unquarantined` → "Task unquarantined"
- `checklist.item.created` → "Checklist item created"
- `element.created` → "Element created"
- `element.updated` → "Element updated"
- `element.archived` → "Element archived"
- `element.deleted` → "Element deleted"
- `list.created` → "List created"
- `list.deleted` → "List deleted"
- `list.updated` → "List updated"
- `entry.created` → "Entry created"
- `entry.deleted` → "Entry deleted"
- `entry.reordered` → "Entry reordered"
- `entry.updated` → "Entry updated"

**Keyboard navigation:**
- Tab reaches all controls (person filter, kind filter, rows, load more).
- Arrow keys move within the list.
- Enter opens the card on the board.
- Esc closes or goes back.
- Visible focus ring (`Look.focusRing`) indicates the focused element.

**Accessibility:**
- Each control has a stable `objectName`, `Accessible.role` and `Accessible.name`.
- State is never colour alone; changes are announced.
- Empty state shows "No activity yet".
- Loading shown with `Skeleton`.
- Error/offline states show "Try again".

**Phone layout:**
- Single-column vertical layout.
- Touch targets at least `Look.minHit` (≥ 44 px).
- No sideways page scroll.

## Agent Path

`GET /api/projects/{id}/activity?limit=`

Session-only today. If a route refuses agent tokens, that is noted plainly; no additional scope is added here.

## Known limits

- Activity route requires `limit >= 100`; the fake declines `limit < 100` so other tab plugins get a chance.
- Engine starts at `limit=20`, steps up to `500` in defined steps.
- Scroll position is preserved on refetch because rows are grouped by day with stable separators.
- Unknown kinds are never shown as raw data or ids; they read as their name with dots turned into spaces.
