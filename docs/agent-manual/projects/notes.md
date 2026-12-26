# Projects Notes tab

Read, create, edit, and delete notes on a project. Notes are plain text with a title, rendered as markdown when read. Raw HTML is shown as text and remote images are not loaded. Only http and https links open; any other address is shown as plain text.

## Routes

All routes require a signed-in session owner/admin, or an approved external agent JWT holding the `project_notes` scope bound to the same project. Session non-owners and wrong-project tokens get a 404 (no existence leak).

- `GET /api/projects/{project_id}/notes` - list notes, newest change first. Returns `{"items":[{id, project_id, title, body, author_id, author_kind, created_at, updated_at}, ...]}`.
- `POST /api/projects/{project_id}/notes` - create a note. Body: `{"title": "...", "body": "..."}`. Returns the created note row.
- `PATCH /api/projects/{project_id}/notes/{note_id}` - update title/body. Body: `{"title"?: "...", "body"?: "..."}`. Returns the updated row. The route takes no version/`updated_at`; a client that needs conflict detection must read the note first (via `GET /api/projects/{project_id}/notes`) and compare `updated_at` before writing.
- `DELETE /api/projects/{project_id}/notes/{note_id}` - delete a note. Returns `{"ok": true}`. Deletion is final (this store has no trash).

## Native app

Launch focused on the Notes tab:

    taos-projects --project <project id> --tab notes

The Notes tab lists notes by last change with title, first line, author name, and time; supports text filter; shows a markdown read view; creates a note with title + plain text; edits a note; and deletes only after confirmation with an explicit "cannot be undone" warning. Desktop shows list and note side by side; phone uses two pages.

The author is shown by name (from the agent registry, and the signed-in person's own name); a member the registry does not name, and any other author nobody knows, reads "Unknown".

The new note or edit form stays open until the controller says the note was saved. When saving fails, the form keeps every letter and shows the reason inside the form with Try again. Before saving an edit the app reads the note again and compares `updated_at`; if it changed elsewhere it shows both versions and lets the person keep their text or take the other version. Leaving with unsaved text asks to Save, Discard, or Stay (including project switch); a tab switch keeps the draft in memory and sign-out does not write it to disk. On the phone, a delete goes back to the list only after the note was deleted. The tab asks for the notes again each time it comes on screen and when another project is chosen.

The native app signs in with a person session (no agent-token flag). Agent access is through the routes above with a `project_notes`-scoped token bound to the project (PATCH `/api/projects/{project_id}/notes/{note_id}` for edits). Session/token refusal behavior follows the route: no session and no valid token yields a 404.
