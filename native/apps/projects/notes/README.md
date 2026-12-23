# Projects: Notes tab

Read, create, and delete notes for a project.

## What it does

- Lists notes by last change (newest first) with title, first line, author, and time.
- Filters notes by text (title/body/author).
- Shows a read view with markdown rendering. Raw HTML is escaped as text; remote images are not loaded.
- Creates a note with a title and plain text body.
- Deletes a note only after confirmation with an explicit "cannot be undone" warning (this store has no trash).
- Desktop: list and note side by side. Phone: list page and note page with Back.

## Routes

- `GET /api/projects/{id}/notes` - list notes (`{"items":[...]}`)
- `POST /api/projects/{id}/notes` - create note (`{"title","body"}`)
- `PATCH /api/projects/{id}/notes/{note_id}` - update note (`{"title"?,"body"?}`)
- `DELETE /api/projects/{id}/notes/{note_id}` - delete note (`{"ok": true}`)

These routes accept the signed-in project owner/admin or an approved external agent JWT with the `project_notes` scope bound to the same project. No session / wrong project returns 404.

## Keys

- `tab-notes` / `pill-notes` - tab selector (shell)
- `newNoteButton` - create a note
- `notesFilterField` - filter notes
- `noteRow-<id>` - note list row
- `noteTitleField`, `noteBodyField`, `saveNoteButton`, `cancelNoteButton` - compose form
- `noteBodyView` - markdown read view
- `deleteNoteButton`, `confirmDeleteNoteButton`, `cancelDeleteNoteButton` - delete confirmation
- `notesRetryButton` - retry after error
- `noteBackButton` - phone back from detail

## Parity

| Web feature | Native state | Note |
|---|---|---|
| List notes by last change | Done | Sorted by `updated_at` desc; shows title, first line, author, time. |
| Filter notes | Done | Client-side text filter over title/body/author. |
| Read note with markdown | Done | Markdown rendered via shared chat markdown; raw HTML escaped; no remote image loading. |
| Create note (title + plain text) | Done | One Save button posts title/body. |
| Delete note with confirmation | Done | Confirm step states deletion cannot be undone. |
| Desktop split view | Done | List and note side by side. |
| Phone two-page flow | Done | List then detail page with Back. |
