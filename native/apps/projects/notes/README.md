# Projects: Notes tab

Read, create, edit, and delete notes for a project.

## What it does

- Lists notes by last change (newest first) with title, first line, author name, and time.
- Filters notes by text (title, body, author name). The list follows `NotesEngine.visibleNotes`, which changes with the notes, the names and `searchText`.
- Shows a read view with markdown rendering. Raw HTML is escaped as text; remote images are not loaded.
- Opens only http and https links, checked in C++ by `NotesEngine.openLink`. Any other address is shown as plain text and opens nothing. Web links are drawn in the accent colour.
- Shows the author's name from the agent registry; the signed-in person's own notes show their name. A member neither of them names, and any other author nobody knows, reads "Unknown", never a raw id.
- Creates a note with a title and plain text body, and edits an existing note (Edit) in a plain-text editor (Ctrl+S saves). An unsaved-changes mark shows while the draft differs from the note as opened.
- Leaving the editor with unsaved text (opening another note, Back, or a project switch) asks to Save, Discard, or Stay. A tab switch keeps the draft in memory; sign-out does not write the draft to disk.
- Before saving an edit, the app reads the note again. If `updated_at` differs from the version that was opened, it shows both versions and lets the person keep their text or take the version from the controller.
- The form stays open while the note is saved (Save says "Saving..." and cannot be pressed twice). It closes only when the note was saved. When saving fails, the form stays open with every letter and a Try again action in the form, in plain words.
- Deletes a note only after confirmation with an explicit "cannot be undone" warning (this store has no trash). On the phone the note page goes back to the list only after the note was deleted; when deleting fails it stays and says so.
- Asks for the notes each time the tab comes on screen, and when another project is chosen while the tab is open.
- Desktop: list and note side by side. Phone: list page, then the note or the form as its own page with Back.
- One object tree for desktop and phone; `root.narrow` changes its shape.

## Routes

- `GET /api/projects/{id}/notes` - list notes (`{"items":[...]}`)
- `POST /api/projects/{id}/notes` - create note (`{"title","body"}`)
- `PATCH /api/projects/{id}/notes/{note_id}` - update note (`{"title"?,"body"?}`)
- `DELETE /api/projects/{id}/notes/{note_id}` - delete note (`{"ok": true}`)
- `GET /api/agents/registry` and `auth.me` - the names of the authors (the members route carries no names)

These routes accept the signed-in project owner/admin or an approved external agent JWT with the `project_notes` scope bound to the same project. No session / wrong project returns 404.

## Keys

- `tab-notes` / `pill-notes` - tab selector (shell)
- `newNoteButton` - create a note
- `notesFilterField` - filter notes
- `noteRow-<id>` - note list row
- `noteTitleField`, `noteBodyField`, `saveNoteButton`, `cancelNoteButton` - compose form
- `noteUnsavedMark` - shown when the draft has unsaved changes
- `noteFormError` - why a save failed, inside the form
- `noteConflictBox`, `noteConflictKeepMine`, `noteConflictShowTheirs` - conflict between local draft and a newer version on the controller
- `noteLeaveDialog`, `noteLeaveSave`, `noteLeaveDiscard`, `noteLeaveStay` - confirm leaving with unsaved text
- `noteBodyView` - markdown read view
- `editNoteButton` - edit the open note
- `deleteNoteButton`, `confirmDeleteNoteButton`, `cancelDeleteNoteButton` - delete confirmation
- `noteDeleteError` - why a delete failed, inside the confirmation
- `noteActionError` - why a delete failed, under the note
- `notesRetryButton` - retry after error
- `noteBackButton` - phone back from the note or the form

## Parity

| Web feature | Native state | Note |
|---|---|---|
| List notes by last change | Done | Sorted by `updated_at` desc; shows title, first line, author name, time. |
| Filter notes | Done | Client-side text filter over title, body and author name. |
| Read note with markdown | Done | Markdown rendered via shared chat markdown; raw HTML escaped; no remote image loading; only web links open. |
| Create note (title + plain text) | Done | One Save button posts title/body; the form waits for the answer. |
| Edit note | Done | Edit opens the form with the note; Save sends PATCH. |
| Delete note with confirmation | Done | Confirm step states deletion cannot be undone. |
| Desktop split view | Done | List and note side by side. |
| Phone two-page flow | Done | List then detail page with Back. |
