# Projects: Activity tab

The Activity tab shows a project's history in plain words, grouped by day, newest first. It is on (`TabInfo.qml`
`ready: true`).

## Files

| File | What it does |
|------|--------------|
| `TabInfo.qml` | The tab: id `activity`, order 90, glyph `history` |
| `ActivityTab.qml` | The page: one column with the filters, the list and Load more; the skeleton, empty and error states; listens to the board |
| `ActivityRow.qml` | One line: a day heading, or an entry (kind glyph, name, words, time, the card's title); a card row opens the card |
| `src/activityengine.*` | `ActivityEngine` (Taos.Projects 1.0): asks, names, groups, filters, steps the limit |
| `src/activitywords.*` | Every activity kind the controller logs, in plain words |
| `tests/tst_projects_activity.cpp` | The engine alone, then the page in the real app against the fake controller |
| `tests/fake_activity.py` | The fake's plugin for `GET /api/projects/{id}/activity?limit=` with limit 100 or more |

## Routes

| Route | Use |
|-------|-----|
| `GET /api/projects/{id}/activity?limit=` | The entries, newest first. The engine asks 100, then 250, then 500 (the controller's most) |
| `GET /api/projects/{id}/members` | Who is in the project |
| `GET /api/agents/registry` | The names of the agents (display name, else handle); a handle and a canonical id are one person |

Session only: the activity route answers the project's owner or an admin; agent tokens do not reach it.

## When it asks

- Once each time the page comes on screen (`active` and `projectId` both bound by the page), through the same two
  second gap as below: the board hears only card changes, so an entry logged while the tab was away shows now.
- Then only when the board engine says something changed for this project (`countsChanged` while
  `selectedProjectId` is this project), through a single shot timer that lets one request through every two
  seconds. A change that arrives while a request runs leads to one more request after it.
- Never while another tab shows (`active` false); coming back asks once, and the rows and the scroll position stay
  while it does.
- A project change drops whatever was on its way for the old project, resets the filters and the limit, and asks
  for the new one.
- The names are asked once per project, once more when an entry names an actor they do not know, and again when
  another person signs in. Who is signed in comes from the board (`BoardEngine.currentUserId`), not from a request here.

## On screen

- The skeleton shows only while the first answer is on its way and there are no rows; a refresh keeps the rows and
  the scroll position (the rows are replaced only when they differ).
- A row about a card shows the card's title when the board knows the card, never an id, and opens it with
  `BoardEngine.selectCard` and the board tab. A row without a card cannot be pressed.
- Names: the signed-in person's own entries read "You". Other actors show the registry's display name or handle; a person member the registry does not name
  reads "A project member", never the id. Anyone else reads "Unknown".
- The person filter goes by the actor id and shows the name; the kind filter goes by the raw kind. The kind glyph
  comes from the kind, not from the translated words.
- Refused or offline with rows on screen: a banner with "Try again" above the rows. With no rows: plain words and
  "Try again".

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

Any other kind reads as its name with dots turned into spaces (`some.random.kind` reads "some random kind").

## Parity table (web vs native)

| Web feature | Native state | Note |
|-------------|--------------|------|
| Activity rows with kind names | Done | Plain words from `activitywords` |
| Grouped by day, newest first | Done | Today, Yesterday, then the date; calendar days, also when the clocks change |
| Filter by person | Done | By actor id, shown by name |
| Filter by kind | Done | By raw kind |
| Load more | Done | 100, 250, 500 |
| Follow changes | Done | On the board's change signal, at most once every two seconds |
| Names from the registry | Done | Members and the agent registry |
| Open the card of a row | Done | On the board, with its inspector |

## Tests and fake

`tst_projects_activity` runs the engine alone (words, days, limits, the kind filter, no ids on screen) and the page
in the real app (`Main.qml` through the shared fake controller, as the other tab tests do; nothing in the app's
CMakeLists.txt). `fake_activity.py` owns only `GET /api/projects/{id}/activity` with `limit` of 100 or more in
the query string; it answers from the main fake's own activity log, so the board's card detail reads the same feed.
Control: `{"activity": {"add": {"prj-x": [rows]}, "hold_ms": {"prj-x": n}}}`; stats: `activity_reqs`.

## Known limits

- While the tab is on screen, an entry that changes no card (a member added, a list or element change) shows on the
  next card change or when the tab is opened again: the board's change signal is about cards.
- Another person of the project reads "A project member": no controller route gives a person's name yet.
