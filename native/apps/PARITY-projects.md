# Projects: parity with the web app

Web source: `desktop/src/apps/ProjectsApp/` on dev. Native: `native/apps/projects/`. One row per tab; each tab's README
says what it does and what is still missing. The web's Tasks tab has no tab here: the Board and My work cover it.

| Tab | Web tab | Native | Detail |
|---|---|---|---|
| New project | New Project dialog | name, short name, description; no starting elements | [create](projects/create/README.md) |
| Board | board | the default: columns and lanes, card detail, claim, release, close, filters, My work, live and offline | [native README](../README.md#projects-tabs) |
| Overview | workspace and community | not built yet | [overview](projects/overview/README.md) |
| Messages | messages | not built yet | [messages](projects/messages/README.md) |
| Files | files | not built yet | [files](projects/files/README.md) |
| Canvas | canvas | not built yet | [canvas](projects/canvas/README.md) |
| Lists | lists | not built yet | [lists](projects/lists/README.md) |
| Notes | none yet (routes only) | not built yet | [notes](projects/notes/README.md) |
| Routines | routines | not built yet | [routines](projects/routines/README.md) |
| Decisions | decisions | not built yet | [decisions](projects/decisions/README.md) |
| Activity | activity | not built yet | [activity](projects/activity/README.md) |
| Timeline | none (a disabled button) | not built yet | [timeline](projects/timeline/README.md) |
| Members | members | not built yet (the Members dialog: list, remove, invite, revoke) | [members](projects/members/README.md) |
| Settings | none yet (routes only) | not built yet | [settings](projects/settings/README.md) |

## Smaller gaps on the board

| Web feature | Native | Card |
|---|---|---|
| Starting elements while creating a project | the project is created without them ([new project](projects/create/README.md)) | open |
| Per-page paging of cards (`limit`, `before`, `updated_since`, counts) | the whole list is fetched and Done is windowed in the app; needs the controller paging route | open |
| Device tag on held cards | the holder shows without it; needs the agents list joined to the holder | open |
| Swipe actions on a phone tile | long press and the dots open the move menu | open |
| Assignee edit (with labels and priority) on an existing card | labels and priority are set when a card is created | tsk-u3tr5m |
