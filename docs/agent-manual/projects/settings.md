# Projects Settings tab

A signed-in person renames, describes, archives or deletes one project here:
`GET /api/projects/{id}` loads it, and the tab writes back only the fields that changed.

## Open the tab

    taos-projects --project <id> --tab settings

The same as picking Settings in the running app's tab bar for the project. The tab shows nothing while `active` is false.

## By route

- `PATCH /api/projects/{id}`  `{"name": "...", "description": "..."}`
  Send only the changed field; never `settings`. A taken name answers `409` with `field` (`name`), `taken` and `suggestions`.
- `POST /api/projects/{id}/archive`  archive after confirmation.
- `POST /api/projects/{id}/unarchive`  bring an archived project back.
- `DELETE /api/projects/{id}`  delete. Requires typing the exact project name. Deletion marks the project deleted, archives its chat channels, and renames its folder on the controller; it does not erase data and cannot be undone from the app.
- `GET /api/projects?status=archived`  list archived projects for Bring back.

The settings tab itself never sends `settings` (the settings key/value editor is a different card).

## Agent tokens

All of these routes need a signed-in person's session. An agent's own token is refused with 401: ask the owner to make the change.

## Keyboard and accessibility

Full keyboard path: Tab reaches everything, arrows move in lists, Enter opens, Esc closes or goes back, visible focus ring. Every control has a stable `objectName`, `Accessible.role` and `Accessible.name`; state is never colour alone and changes are announced.
