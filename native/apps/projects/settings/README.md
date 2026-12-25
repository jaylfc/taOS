# Projects Settings tab

## What it does

The Settings tab manages a single project:

- Rename and edit the project description, with Save and Undo.
- Show the short name (slug) and project ID as read-only values with Copy actions.
- Archive the project after confirmation. Archived projects can be brought back from the Archived projects list.
- Delete the project after typing the project name. Deletion marks the project deleted, archives its chat channels, and renames its folder on the controller. It does not erase data and cannot be undone from the app.

After a save or Bring back, `BoardEngine::reloadProjects()` reads the list of projects again (`refresh()` reads only cards). After archive or delete, `BoardEngine::leaveProject()` opens the next project, or the empty screen (`src/boardleave.cpp`).

## Routes

- `GET /api/projects/{id}` - load project details.
- `PATCH /api/projects/{id}` - save changed `name` and/or `description` only. The request never sends `settings`.
- `POST /api/projects/{id}/archive` - archive project.
- `POST /api/projects/{id}/unarchive` - bring archived project back.
- `DELETE /api/projects/{id}` - delete project.
- `GET /api/projects?status=archived` - list archived projects for Bring back.

## Keyboard and accessibility

- Full Tab focus path across fields, Save/Undo, Copy buttons, archive/delete controls, and archived-project actions.
- Enter activates focused buttons. Space toggles/activates buttons.
- Every interactive control has a stable `objectName` and accessible name/role via Taos.Apps controls.
- Errors are shown as plain text StatusBanner/FormField messages, not raw JSON.
- State is not color-only: actions include text labels and disabled states.

## Parity

| Web feature | Native state | Note |
|---|---|---|
| Rename project | Done | Save/Undo; taken name shows suggestions from 409 response. |
| Edit description | Done | Saved through PATCH with only changed field. |
| Read-only slug/id | Done | Copy buttons; slug is not editable. |
| Archive project | Done | Confirmation before archive; moves to next project when possible. |
| Archived projects list | Done | `GET /api/projects?status=archived` + Bring back action. |
| Delete project | Done | Requires exact project name; explains controller behavior. |
| Settings key/value editor | Not in this card | Project settings routes exist but are out of scope for this tab card. |
