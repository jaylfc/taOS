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
- `PATCH /api/projects/{project_id}/lists/{list_id}/entries/{entry_id}` - change an entry. Body: `{"text"?, "category"?, "status"?, "done"?, "position"?}`. A field that is left out stays as it is. `"category": ""` clears the category; a null value means do not change that field. Returns the updated row.
- `DELETE /api/projects/{project_id}/lists/{list_id}/entries/{entry_id}` - remove an entry. Returns `{"ok": true}`.
- `POST /api/projects/{project_id}/lists/{list_id}/entries/reorder` - Body: `{"entries": [{"id": "...", "position": 0}, ...]}`. Returns `{"ok": true}`, or 400 when an entry is not in the list.

The reorder route takes the WHOLE list in one request: every entry of the list, in its new order, with positions
0..n-1. Hidden entries (filtered out by the status filter or Hide done) must still be included, so they keep
their stored place. The native page sends one request per move and rolls the on-screen order back on a 400.

## Native app

Open the Lists tab:

    taos-projects --project <project id> --tab lists

The native app signs in with a person's session; it has no agent-token launch flag. An agent uses the routes above
with a token holding `project_lists` for that project.

The Lists tab shows the rail of lists with open counts, creates and deletes lists (delete asks first and names the
list and its entries), shows entries in stored order with a done box, adds entries with the quick add, and removes
an entry after asking. It refreshes on F5 and when the tab comes back on screen; there is no live stream for lists.
On a phone the rail is the first page and a list the second, with Back.

## Editing entries and lists

- An entry is edited in place with F2, Enter or a double click (the pencil button does the same). The editor shows
  the text, the status as a word (new, seen, actioned, discuss) in a drop-down, the category as text, and the
  original text when it differs. Enter saves, Esc cancels. Only the fields that changed are written. A blank text
  stays in the editor. A change shows at once and the old value returns, with one plain line, if the controller
  refuses it.
- The status is also set from the chip on the row: open it and pick a word, and only the status is written. A
  category chip is shown only when the entry has one. "No category" sends `"category": ""`, which clears it. A
  field left out of the PATCH stays as it is.
- When the edited text differs from the original, the row offers one button, "Show original", which becomes
  "Hide original". An entry that has never been edited shows no such button.
- A list is renamed the same way: F2 or a double click on the list in the rail, or Rename beside the open list's
  title, on a desktop and on a phone. Enter saves, Esc cancels.
- A refused edit or rename puts the old text or name back and says so; nothing is left half-changed.

## Agent path for an edit

`PATCH /api/projects/{id}/lists/{list}/entries/{entry}` with `{"text"?, "status"?, "category"?}` (and `{"done"}`
for the tick) edits one entry and returns the updated row. A field that is left out stays as it is.
`"category": ""` clears the category, and a null value means do not change that field. `original_text` is never
changed by this route, so an edit keeps the original for "Show original". `PATCH /api/projects/{id}/lists/{list}`
with `{"title": "..."}` renames a list.

A route refusing an agent token is written plainly here rather than worked around: these list routes accept a
session owner/admin or an approved external agent JWT holding the `project_lists` scope bound to the project. If a
caller's token does not hold that scope or is bound to another project, the route answers 404.

## Reorder and filters for an agent

Reorder with the route above: send every entry id with its new position, in one request. The body must contain
all entries of the list, including any the screen is hiding, or the answer is 400 and nothing moves.

The status filter and Hide done are a screen setting, kept per project, not a route parameter: the routes always
return the whole list in stored order and the page filters what it draws. An agent that wants a filtered view
reads the entries and filters them itself; the page's filter only changes which rows are shown, never the order
the controller stores.
