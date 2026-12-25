# Projects Lists tab

The shared lists of a project: each list holds entries that can be ticked off.

## Routes

All routes accept a signed-in session of the project owner or an admin, or an approved external agent JWT holding
the `project_lists` scope bound to the same project. No route here refuses agent tokens. A session that is not the
owner, and a token bound to another project, get a 404 (the project's existence is not revealed).

- `GET /api/projects/{project_id}/lists` - the lists, oldest first. Returns `{"items":[{id, project_id, title, description, status, created_by, created_at, updated_at}, ...]}`.
- `POST /api/projects/{project_id}/lists` - create a list. Body: `{"title": "...", "description"?: "..."}`. Returns the list row.
- `GET /api/projects/{project_id}/lists/{list_id}` - one list row.
- `PATCH /api/projects/{project_id}/lists/{list_id}` - change a list. Body: `{"title"?, "description"?, "status"?}`. Returns the updated row.
- `DELETE /api/projects/{project_id}/lists/{list_id}` - delete a list. Returns `{"ok": true}`.
- `GET /api/projects/{project_id}/lists/{list_id}/entries` - the entries in stored order. Returns `{"items":[{id, list_id, project_id, text, original_text, category, status, done, author_kind, author_id, edited_by, position, created_at, updated_at}, ...]}`. `done` is 0 or 1.
- `POST /api/projects/{project_id}/lists/{list_id}/entries` - add an entry at the end. Body: `{"text": "...", "category"?, "position"?}`. Returns the entry row.
- `PATCH /api/projects/{project_id}/lists/{list_id}/entries/{entry_id}` - change an entry. Body: `{"text"?, "category"?, "status"?, "done"?, "position"?}`. Returns the updated row.
- `DELETE /api/projects/{project_id}/lists/{list_id}/entries/{entry_id}` - remove an entry. Returns `{"ok": true}`.
- `POST /api/projects/{project_id}/lists/{list_id}/entries/reorder` - Body: `{"entries": [{"id": "...", "position": 0}, ...]}`. Returns `{"ok": true}`, or 400 when an entry is not in the list.

## Native app

Open the Lists tab:

    taos-projects --project <project id> --tab lists

The native app signs in with a person's session; it has no agent-token launch flag. An agent uses the routes above
with a token holding `project_lists` for that project.

The Lists tab shows the rail of lists with open counts, creates and deletes lists (delete asks first and names the
list and its entries), shows entries in stored order with a done box, adds entries with the quick add, and removes
an entry after asking. It refreshes on F5 and when the tab comes back on screen; there is no live stream for lists.
On a phone the rail is the first page and a list the second, with Back.
