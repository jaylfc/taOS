# Projects: Activity tab

The Activity tab shows a project's history in plain words, grouped by day, newest first.

## Routes

| Route | Method | Description |
|-------|--------|-------------|
| `/api/projects/{id}/activity?limit=` | GET | Activity rows for the project. The route requires `limit >= 100`; for `limit < 100` the fake declines (`False`) so other tab plugins get a chance to answer. |
| `/api/projects/{id}/activity?limit=<100` | GET | Declined by this tab's fake: returns `False`, never a greedy answer. |

## Keys

| Key | Action |
|-----|--------|
| `TabInfo.qml` | `ready: true` to show the tab; `ready: false` to hide it |
| `activitywords` | Maps every activity kind the controller logs to a plain word; unknown kinds get dots turned into spaces |
| `ActivityEngine` | Fetches activity via `Taos::Projects::activity`, groups by day, supports `loadMore()` up to limit 500, filters by person/kind, does no work while `active` is false |
| `ActivityRow` | Row delegate: kind glyph, person name, kind words, plain identifier; opens the card on the board on click or Enter |

## Activity kinds (mapped to plain words)

| Kind | Word |
|------|------|
| `project.created` | Project created |
| `project.updated` | Project updated |
| `project.settings.updated` | Project settings updated |
| `project.archived` | Project archived |
| `project.deleted` | Project deleted |
| `member.added` | Member added |
| `member.removed` | Member removed |
| `member.grants_revoked` | Member grants revoked |
| `project.lead_changed` | Project lead changed |
| `task.created` | Task created |
| `task.claimed` | Task claimed |
| `task.claimable` | Task marked claimable |
| `task.closed` | Task closed |
| `task.qmd_index_failed` | Task indexing failed |
| `task.reopened` | Task reopened |
| `task.unquarantined` | Task unquarantined |
| `checklist.item.created` | Checklist item created |
| `element.created` | Element created |
| `element.updated` | Element updated |
| `element.archived` | Element archived |
| `element.deleted` | Element deleted |
| `list.created` | List created |
| `list.deleted` | List deleted |
| `list.updated` | List updated |
| `entry.created` | Entry created |
| `entry.deleted` | Entry deleted |
| `entry.reordered` | Entry reordered |
| `entry.updated` | Entry updated |

Any kind the controller logs that is not in the table reads as its name with dots turned into spaces (e.g. `some.random.kind` → `some random kind`), never as raw data or an id.

## Parity table (web vs native)

| Web feature | Native state | Note |
|-------------|------------|------|
| Activity rows with kind names | Shown via `activitywords` | Plain words like "Task created", "Project updated" |
| Grouped by day, newest first | Implemented | Day separators between days |
| Filter by person | Available | Person combobox in the toolbar |
| Filter by kind | Available | Kind combobox in the toolbar |
| Load more (steps 20→50→100→250→500) | Implemented | Says when the limit of 500 is reached |
| Refetch on board events, at most every 2s | Engine polls at 2s while active | Scroll position preserved on refetch |
| Unknown kind → plain words | Implemented | Dots → spaces, never raw JSON |
| Names from the registry | Falls back to "Unknown", never an id | The project member registry is not exposed to this slice yet |

## Known limits

- The activity route requires `limit >= 100`; the fake declines `limit < 100` so other tab plugins get a chance.
- The engine starts at `limit=20` and steps up to `500`; `loadMore()` stops at 500.
- Scroll position is preserved on refetch because rows are grouped by day with stable separators.
- Unknown kinds are never shown as raw data or ids; they read as their name with dots turned into spaces.
- The engine does no work while `active` is false (another tab is showing).
