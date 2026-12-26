### Added

- Lists entries can now be reordered: drag a row, or press Alt+Up / Alt+Down with a row focused, or choose
  Move up / Move down from the row's menu. One request sends the whole list's new order; if the controller
  refuses, the order rolls back and a plain line says so, and the new place is announced. In
  `native/apps/projects/lists` (Projects app, Lists tab).
- The entries list can be filtered by status (All, new, seen, actioned, discuss) and Hide done, in a row above
  the entries; both are remembered per project. While a filter is on, reordering still sends every entry, so
  hidden entries keep their stored place. In `native/apps/projects/lists` (Projects app, Lists tab).
- Agent path: `POST /api/projects/{id}/lists/{list}/entries/reorder` with
  `{"entries": [{"id": "...", "position": 0}, ...]}` for every entry of the list in its new order. It returns
  `{"ok": true}` or 400 when an entry is not in the list. The status filter and Hide done are screen settings
  kept per project, not route parameters; the routes always return the whole list in stored order.
- Phone: reordering uses the same controls without a keyboard (the row menu has Move up / Move down) and the
  filter row sits above the entries. On a phone the rail is still the first page and a list the second, with Back.
- Known limits: the reorder is one request per move and the whole list, so a very long list sends a large body;
  the filter is client side and does not change what the controller stores; a refused move rolls back the
  visible order and re-reads nothing, so the controller already holds the old order.
