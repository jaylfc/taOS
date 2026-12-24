# taOS Projects App (Native)

The native Qt/QML implementation of the Projects board. Kanban, Lanes, and phone layouts with live updates, optimistic moves, and full keyboard/touch support.

## Views

- **Kanban** (`Board.qml`): three columns: Ready, In progress, Done. Each scrolls independently.
- **Lanes** (`Lanes.qml`): horizontal swimlanes grouped by assignee, parent, label, or priority; each lane has the same three columns.
- **Phone** (`PhoneLayout.qml`): one column at a time with a segmented control (Ready / In progress / Done) and swipe to switch.

All views share `BoardEngine` (C++) for logic, models, filters, and network.

## Filters

| Filter | Property | QML binding | CLI flag |
|--------|----------|-------------|----------|
| Search | `filterSearch` | `engine.filterSearch` | `--search <text>` |
| Assignee | `filterAssignees` | `engine.filterAssignees` | (multi, toggled in UI) |
| Labels | `filterLabels` | `engine.filterLabels` | `--label <id>` (multi) |
| Priority | `filterPriorities` | `engine.filterPriorities` | `--priority <n>` (multi) |
| **Hide finished** | `hideFinished` | `engine.hideFinished` | `--hide-finished` |

The **Hide finished** filter removes cards with status `closed` from all views:
- Kanban: the Done column disappears; Ready and In progress expand to fill the width.
- Lanes: the Done header and all lane Done columns disappear.
- Phone: the Done segment is dropped from the segmented control and pager; the chosen segment stays visible.

The switch appears in the filter panel (desktop) and the filter sheet (phone). It is counted in `activeFilterCount` and cleared by the **Clear** button.

Hiding changes only what is shown. `doneCount` and the Done model stay as they are without the switch, so the
counts stay true; the views leave the Done column out. The other filters (search, assignee, label, priority)
still narrow every column, Done included.

The choice is remembered per project in `hide-finished.ini`, beside `tabs.ini` in the board cache directory
(`BoardCache::directory()`, or `$TAOS_PROJECTS_CACHE`). It is read when a project is opened, so choosing another
project shows that project's own choice. **Clear** saves "off". A missing or unreadable file means off.
`--hide-finished` turns it on for this start only, for the project the launch opens, and is not saved; a choice
made afterwards in that project is saved as usual. Choosing another project shows that project's own choice.

When a card goes to Done while Hide finished is on, or Hide finished is switched on while a finished card is shown
and has the keyboard cursor or is selected, the cursor and the selection move to the next visible card (the next in
the same column, else the one before it, else the first visible card), or to none when no card is shown. A finished
card opened on purpose (from search, the palette or `--card`) stays open through later rebuilds.

## Launch flags

```
--project <id>          open this project
--card <id>             select this card
--view kanban|lanes     initial view mode
--group assignee|parent|label|priority  lane grouping
--search <text>         initial search
--label <id>            toggle label filter (repeatable)
--priority <n>          toggle priority filter (repeatable)
--hide-finished         start with Hide finished on
--tray                  open the Needs attention tray
--new                   open the New card dialog
--filters               open the filter panel/sheet
--palette               open the command palette (phone: Search tab)
--menu <id>             open the move menu for a card
```

## Agent API

An agent can fetch open/claimed tasks for a project:

```
GET /api/projects/{id}/tasks?status=open,claimed
```

The native app launches with `--hide-finished` to achieve the same effect client-side (the controller does not yet support a `hide_finished` query parameter). If a route refuses agent tokens, the response is a plain 401/403 with a user-facing message; no additional scope is added here.

## Parity with Web (desktop/src/apps/ProjectsApp)

| Web feature | Native state | Note |
|-------------|--------------|------|
| Kanban board | ✅ `Board.qml` | |
| Lanes view | ✅ `Lanes.qml` | |
| Phone layout | ✅ `PhoneLayout.qml` | |
| Search, assignee, label, priority filters | ✅ | |
| **Hide finished** | ✅ `hideFinished` filter | Added in tsk-xj3j55 |
| Live updates (SSE) | ✅ `BoardEngine::openStream` | |
| Optimistic moves | ✅ `BoardEngine::moveCard` | |
| Keyboard navigation | ✅ Tab, arrows, Enter, Esc | |
| Accessibility (roles, names, focus ring) | ✅ | |
| Theme tokens (Look) | ✅ | No hard-coded colours |

## Architecture

- `BoardEngine` (C++): all logic, models, network, events, filters, optimistic updates.
- `boardlogic.h/cpp`: pure logic: columns, sorting, lanes, filters, move table, events.
- `boardmodels.h/cpp`: `QAbstractListModel` subclasses for cards, lanes, projects.
- `boardcache.h/cpp`: on-disk cache for offline/reconnect.
- QML files: presentation only; bind to `BoardEngine` properties and signals.

## Building and testing

```bash
cmake -S native/apps -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=Release -DTAOS_CARGO_OFFLINE=ON -DCMAKE_PREFIX_PATH="$QT_PREFIX"
nice -n 15 cmake --build "$B" -j2 --target taos-projects tst_projects_logic tst_projects_ui
QT_QPA_PLATFORM=offscreen ctest --test-dir "$B" --output-on-failure -j1 -R '^apps_tst_projects_(logic|ui)'
```

## Themes and accessibility

All colours, radii, spacing, and type sizes come from `Taos.Apps.Look`. No hex or named colours in QML. Tested in dark and light themes, and with live theme switch. Full keyboard path: Tab reaches everything, arrows move in lists, Enter opens, Esc closes/back, visible `Look.focusRing`. Every control has a stable `objectName`, `Accessible.role`, and `Accessible.name`. State is never conveyed by colour alone; changes are announced via `BoardEngine::announce`.

## States

- Loading: `Skeleton` placeholders
- Empty: `EmptyState` with one clear action
- Refused: `StateCard` with reason
- Offline/error: `StatusBanner` with "Try again"
- Unknown counts shown as "unknown", never zero
