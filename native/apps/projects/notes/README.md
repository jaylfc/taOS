# Projects: Notes tab

Read, create, edit, and delete notes for a project.

## What it does

- Lists notes by last change (newest first) with title, first line, author name, and time.
- Filters notes by text (title, body, author name). The list follows `NotesEngine.visibleNotes`, which changes with the notes, the names and `searchText`.
- Shows a read view with markdown rendering. Raw HTML is escaped as text; remote images are not loaded.
- Opens only http and https links, checked in C++ by `NotesEngine.openLink`. Any other address is shown as plain text and opens nothing. Web links are drawn in the accent colour.
- Shows the author's name from the agent registry; the signed-in person's own notes show their name. A member neither of them names, and any other author nobody knows, reads "Unknown", never a raw id.
- Creates a note with a title and plain text body, and edits an existing one (Edit) as plain text. Ctrl+S saves. "Unsaved changes" shows while the text differs from the note as it was opened.
- **Unsaved text is never dropped without a question.** The draft lives in `NotesEngine`, one per project, in memory only. Opening another note, New note, Back, Cancel or Escape asks "Save, Discard or Stay". Changing project asks "Save, Discard or Keep for later": a kept draft waits in its project and is there again on the way back. Closing the window asks too, and closes once the text is saved or thrown away. Changing tab asks nothing and keeps the draft. It is never written to disk.
- **Signing out, or a session that ends by itself, keeps the draft for the person who wrote it.** It waits in memory as long as the Projects window is open (on the window's `ProjectContext`, by person id) and is in the form again after that person signs in. Nobody else who signs in sees it. Closing the window while signed out drops it without a question. A save that was on its way at that moment may have reached the controller: the draft is kept all the same.
- A save belongs to the project of its draft, also when another project is on screen by the time it is answered.
- **A change made somewhere else is never overwritten unseen.** Before saving an edit the app reads the note again. If `updated_at` is not the version that was opened, the form shows the other title and the whole other text under your own, and saves nothing until you choose "Use theirs" or "Keep mine". A third change made meanwhile is shown again. The route takes no version, so a change in the moment between that read and the write is not seen.
- When the page is too short for the form (a small phone), the form scrolls; a conflict brings its two answers into view.
- A note deleted somewhere else keeps your text in the form; saving again makes a new note, also when the delete lands while the save is on its way.
- A save still on its way when the person changes is answered to nobody: it does not touch the next person's text, list or questions.
- The form stays open while the note is saved (Save says "Saving..." and cannot be pressed twice) and closes only when it was saved. When saving fails, every letter stays and the reason is in the form in plain words, with "Try again".
- The first line in the list is plain words: Markdown marks are left out, `snake_case` and `2 * 3` stay as written.
- Deletes a note only after confirmation with an explicit "cannot be undone" warning (this store has no trash). On the phone the note page goes back to the list only after the note was deleted; when deleting fails it stays and says so.
- Asks for the notes each time the tab comes on screen, and when another project is chosen while the tab is open.
- Desktop: list and note side by side. Phone: list page, then the note or the form as its own page with Back.
- One object tree for desktop and phone; `root.narrow` changes its shape.

## Files

- `src/notedraft.*` - a draft and the plain first line of a note, no network
- `src/notesengine.cpp` - the list, the open note, names, delete
- `src/notesengine_draft.cpp` - drafts, the question before leaving, saving, conflicts
- `NotesTab.qml`, `NoteList.qml`, `NoteView.qml`, `NoteEditor.qml`, `NoteLeaveDialog.qml` - the screens; they hold no draft text of their own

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
- `noteConflictBox`, `noteConflictTheirTitle`, `noteConflictTheirs`, `noteConflictUseTheirs`, `noteConflictKeepMine` - the note was changed somewhere else
- `noteLeaveDialog`, `noteLeaveTitle`, `noteLeaveSave`, `noteLeaveDiscard`, `noteLeaveStay`, `noteLeaveError` - the question before unsaved text is left behind (`noteLeaveStay` says "Keep for later" after a project change)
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
| Edit note | Done | Edit opens the form with the note; Save reads the note again, then sends PATCH. Unsaved text and changes made elsewhere are asked about, which the web page does not do. |
| Delete note with confirmation | Done | Confirm step states deletion cannot be undone. |
| Desktop split view | Done | List and note side by side. |
| Phone two-page flow | Done | List then detail page with Back. |

## Pictures

`TAOS_NOTES_SHOTS=<folder> TAOS_THEME_VARIANT=dark|light tst_projects_notes_edit pictures` writes the form, the conflict and the questions, desktop and phone.
