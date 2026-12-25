# Projects: Lists tab

The project's shared lists in the native Projects app: a rail of lists with how many entries are still open,
and the entries of the chosen list in their stored order, each with a done box.

## What it does

- Rail of lists, oldest first, each with its open count (entries not ticked off). A count not read yet is left
  blank, never shown as zero.
- New list: a name field in the rail; Enter or Create makes the list and opens it.
- Delete list only after a confirm that names the list and how many entries go with it.
- Entries in stored order (position, then creation). The done box ticks an entry off or on.
- Quick add under the list title: Enter adds the entry and keeps the focus, so several can be typed in a row.
- An added entry and a tick show at once. When the controller refuses, the change rolls back and a plain
  sentence says so. A refused quick add puts the text back in the box while its list is still the chosen one;
  when another list is chosen by then, the text is not put into that list's box and the sentence does not say it is.
- An entry added or removed while the entries are still loading does not lose the rows still on their way: they
  are asked for again once. An entries answer asked before a tick does not undo the tick, and a count answer
  asked before a change does not put the older count back. After a list is deleted, the counts are read again.
- Space ticks the focused entry and the keyboard stays on that row; the arrows carry on from there.
- Removing an entry (its trash button or Delete) asks first.
- Refresh on F5, with the refresh button, and each time the tab comes back on screen. There is no live stream
  for lists, so changes made elsewhere show on the next refresh. Nothing is asked while the tab is not on screen.
- A refresh keeps the chosen list, the scroll position and the focus. A refresh that fails while rows are shown
  keeps them and says so in one line.
- Phone: the rail is the first page, a list the second, with Back (Esc also goes back).
- Loading shows skeletons, an empty project offers New list, a failed load offers Try again.
- Logic is in `src/listsengine.cpp` and `src/listschanges.cpp` (`ListsEngine`), with shared helpers in
  `src/listsrows.h`; the QML only presents. The entries are drawn by `EntriesView.qml`.
- Tests: `tests/tst_projects_lists.cpp` and `tests/tst_projects_lists_late.cpp` (answers that arrive late while
  something is written, a refused add for a list no longer chosen, and the focus after Space).

## Routes

- `GET /api/projects/{id}/lists` - the lists (`{"items":[...]}`)
- `POST /api/projects/{id}/lists` - create a list (`{"title"}`)
- `DELETE /api/projects/{id}/lists/{list_id}` - delete a list
- `GET /api/projects/{id}/lists/{list_id}/entries` - the entries, and the counts in the rail
- `POST /api/projects/{id}/lists/{list_id}/entries` - add an entry (`{"text"}`)
- `PATCH /api/projects/{id}/lists/{list_id}/entries/{entry_id}` - tick (`{"done": true|false}`)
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
- `Esc` - closes a confirm or the new list field; on a phone, goes back to the rail
- `F5` - refresh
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
| Entry status, category, original text | Not yet | Left for the next Lists cards. |
| Reorder entries | Not yet | The fake answers the route; the page does not use it yet. |
| Rename a list | Not yet | |
| Phone two-page flow | Done | Rail, then list, with Back. |
