# Projects Notes tab

Read, create, and delete notes on a project. Notes are plain text with a title, rendered as markdown when read. Raw HTML is shown as text and remote images are not loaded.

## Routes

All routes require a signed-in session owner/admin, or an approved external agent JWT holding the `project_notes` scope bound to the same project. Session non-owners and wrong-project tokens get a 404 (no existence leak).

- `GET /api/projects/{project_id}/notes` - list notes, newest change first. Returns `{"items":[{id, project_id, title, body, author_id, author_kind, created_at, updated_at}, ...]}`.
- `POST /api/projects/{project_id}/notes` - create a note. Body: `{"title": "...", "body": "..."}`. Returns the created note row.
- `PATCH /api/projects/{project_id}/notes/{note_id}` - update title/body. Body: `{"title"?: "...", "body"?: "..."}`. Returns the updated row.
- `DELETE /api/projects/{project_id}/notes/{note_id}` - delete a note. Returns `{"ok": true}`. Deletion is final (this store has no trash).

## Native app

Launch focused on the Notes tab:

    taos-projects --project <project id> --tab notes

The Notes tab lists notes by last change with title, first line, author, and time; supports text filter; shows a markdown read view; creates a note with title + plain text; and deletes only after confirmation with an explicit "cannot be undone" warning. Desktop shows list and note side by side; phone uses two pages.

The native app signs in with a person session (no agent-token flag). Agent access is through the routes above with a `project_notes`-scoped token bound to the project. Session/token refusal behavior follows the route: no session and no valid token yields a 404.
