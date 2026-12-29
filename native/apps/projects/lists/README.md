# Projects: Lists tab

The project's shared lists in the native Projects app: a rail of lists with how many entries are still open,
and the entries of the chosen list in their stored order, each with a done box.

## What it does

- Rail of lists, oldest first, each with its open count (entries not ticked off). A count not read yet is left
  blank, never shown as zero.
- New list: a name field in the rail; Enter or Create makes the list and opens it.
- Delete list only after a confirm that names the list and how many entries go with it.
- Entries in stored order (position, then creation). The done box ticks an entry off or on.
- Reorder by dragging a row, or with Alt+Up / Alt+Down when a row has the focus, or from the row's Move menu
  (Move up / Move down). One request sends the whole list's new order `{entries:[{id, position}]}`. When the
  controller refuses, the order rolls back and a plain line says so. The new place is announced. The entries
  shown are filtered by the status filter and by Hide done, but the reorder still sends every entry in the
  list, so a hidden entry keeps its stored place.
- Filter by status (All / new / seen / actioned / discuss) and Hide done, in a row above the entries. The two
  are remembered per project. While a filter is on, reordering keeps the hidden entries in their place in the
  order the controller stores; only the rows drawn are filtered.
- Quick add under the list title: Enter adds the entry and keeps the focus, so several can be typed in a row.
- An added entry and a tick show at once. When the controller refuses, the change rolls back and a plain
  sentence says so. A refused quick add puts the text back in the box while its list is still the chosen one;
  when another list is chosen by then, the text is not put into that list's box and the sentence does not say it is.
- An entry added or removed while the entries are still loading does not lose the rows still on their way: they
  are asked for again once. An entries answer asked before a tick does not undo the tick, and a count answer
  asked before a change does not put the older count back. After a list is deleted, the counts are read again.
- Space ticks the focused entry and the keyboard stays on that row; the arrows carry on from there.
- Removing an entry (its trash button or Delete) asks first.
- Editing an entry in place: F2, Enter, a double click or the pencil opens the editor. Enter saves, Esc cancels.
  The editor holds the text, the status (new, seen, actioned, discuss as a word), the category, and the original
  text when it differs. Only the fields that changed are written. A blank text stays in the editor with Save off.
  A change shows at once; when the controller refuses, every field that was sent comes back and one plain line
  says so. The editor keeps what was typed across a refresh.
- Status is a chip on the row (open it, pick a word). Choosing one writes only the status. A category chip is
  shown only when the entry has one; otherwise the category is set in the editor. "No category" clears it.
- When the text and the original differ, the row offers one button, "Show original", which becomes "Hide original".
  An entry that has never been edited shows no such button.
- Rename a list with F2 or a double click on the rail, or with Rename beside the open list's title, on a desktop
  and on a phone. A lists answer that was already on its way does not put the old name back.
- Refresh on F5, with the refresh button, and each time the tab comes back on screen. There is no live stream
  for lists, so changes made elsewhere show on the next refresh. Nothing is asked while the tab is not on screen.
- A refresh keeps the chosen list, the scroll position and the focus. A refresh that fails while rows are shown
  keeps them and says so in one line.
- Phone: the rail is the first page, a list the second, with Back (Esc also goes back). The editor is a bottom
  sheet that stays above the on-screen keyboard. Text is on the first line, chips under it.
- Loading shows skeletons, an empty project offers New list, a failed load offers Try again.
- Logic is in `src/listsengine.cpp`, `src/listschanges.cpp`, `src/listsreorder.cpp` and `src/listorder.cpp`
  (`ListsEngine`), with shared helpers in `src/listsrows.h`; the QML only presents. The entries are drawn by
  `EntriesView.qml`.
- Tests: `tests/tst_projects_lists.cpp`, `tests/tst_projects_lists_late.cpp` (answers that arrive late while
  something is written, a refused add for a list no longer chosen, and the focus after Space),
  `tests/tst_projects_lists_edit.cpp` (partial writes, the one editor, a refused edit or rename, and the phone),
  and `tests/tst_projects_lists_order.cpp` (dragging, phone Move menu and filter, QSettings persistence, pending
  rows, hidden middle neighbour, list switch during reorder, and rapid queued moves).
  `tests/test_fake_lists.py` checks the fake itself: a write it still holds when the next test reseeds is
  answered 410 and changes nothing.

## Routes

- `GET /api/projects/{id}/lists` - the lists (`{"items":[...]}`)
- `POST /api/projects/{id}/lists` - create a list (`{"title"}`)
- `DELETE /api/projects/{id}/lists/{list_id}` - delete a list
- `GET /api/projects/{id}/lists/{list_id}/entries` - the entries, and the counts in the rail
- `POST /api/projects/{id}/lists/{list_id}/entries` - add an entry (`{"text"}`)
- `PATCH /api/projects/{id}/lists/{list_id}` - rename (`{"title"}`). A field left out stays as it is.
- `PATCH /api/projects/{id}/lists/{list_id}/entries/{entry_id}` - tick (`{"done": true|false}`), or an edit
  (`{"text"?, "status"?, "category"?}`). Only the fields that changed are sent. `"category": ""` clears it;
  a field left out stays as it is.
- `POST /api/projects/{id}/lists/{list_id}/entries/reorder` - reorder the whole list in one request.
  Body: `{"entries": [{"id": "...", "position": 0}, ...]}` with every entry of the list in its new order
  (positions 0..n-1, hidden entries included). Returns `{"ok": true}`, or 400 when an entry is not in the list.
  The page sends one request per move and rolls back the on-screen order when the controller answers 400.
- `DELETE /api/projects/{id}/lists/{list_id}/entries/{entry_id}` - remove an entry

The fake for tests is `tests/fake_lists.py`; it also answers PATCH on a list and the reorder route, which this
first part does not use yet.

## Keys

- `Ctrl+N` - new entry: the quick add takes the focus
- `Enter` in the quick add - add the entry
- `Up` / `Down` - move in the rail and in the entries
- `Enter` on a list - open it
- `Space` on an entry - tick it off or on
- `Delete` on an entry - asks to remove it; on a list in the rail - asks to delete the list
- `F2`, `Enter` or a double click on an entry - open the editor (Enter saves, Esc cancels); on a list - rename it
- `Rename` beside the open list's title - rename that list, on a desktop and on a phone
- `Esc` - closes an editor or a confirm, or the new list field; on a phone, goes back to the rail
- `F5` - refresh
- `Alt+Up` / `Alt+Down` on an entry - move it up or down one place (one reorder request; rolls back if refused)
- `Move up` / `Move down` in an entry's menu - the same move, chosen from the menu
- `Tab` - moves through every control; the focused control shows a focus ring

## Parity

| Web feature | Native state | Note |
|---|---|---|
| Rail of lists | Done | Oldest first, as the controller returns them. |
| Open counts in the rail | Done | Read from each list's entries. |
| Create a list | Done | Inline name field instead of a dialog. |
| Delete a list with confirm | Done | The confirm names the list and its entry count. |
| Entries in stored order | Done | |
| Done box | Done | Shows at once, rolls back when refused. |
| Quick add | Done | Keeps the focus after Enter. |
| Remove an entry with confirm | Done | Trash button or Delete. |
| Edit an entry in place | Done | F2, Enter, a double click or the pencil. Enter saves, Esc cancels. Only the fields that changed are written. A blank text stays in the editor. |
| Status | Done | A chip on the row. Choosing one writes only the status. |
| Category | Done | A chip only when the entry has one. No category clears it. Otherwise it is set in the editor. |
| Original text | Done | One button: Show original, which becomes Hide original. |
| Rename a list | Done | F2 or a double click on the rail, or Rename beside the open list's title, on desktop and phone. |
| Reorder entries | Done | Drag a row, or Alt+Up / Alt+Down, or Move up / Move down in the menu. One request for the whole list; rolls back and announces when refused. |
| Filter by status and Hide done | Done | Remembered per project. The reorder still sends every entry, so hidden ones keep their stored place. |
| Phone two-page flow | Done | Rail, then list, with Back. The editor is a bottom sheet. |
| Delete an entry after confirm | Done | Trash button or Delete key. |
