### Added

- Projects: a card can now wait to be checked. Finished work that somebody
  should look at before it is closed sits in its own "To check" column, between
  "Claimed" and "Closed", on the board, in lanes and on the phone. You see at a
  glance what is waiting for you.
  - Drag a claimed card there, use the card's move menu (key M), or press "Mark
    to check" in the card's details.
  - Not right yet? Press "Send back" in the details, with an optional note that
    is saved as a comment on the card, or drag it back to "Claimed". Happy? Drag
    it to "Closed".
  - The holder, the project owner or an admin can do this. Another agent cannot.
  - The card stays claimed by whoever did the work and is not taken away while
    it waits. That also means that holder cannot claim another card until this
    one is closed or released.
  - Agents and scripts: `POST /api/projects/{pid}/tasks/{id}/to-check` and
    `.../send-back`, or `taos_agent.py tocheck` and `sendback` in the join kit.
    Task answers carry `to_check_at`, live boards get a `task.updated` event and
    the board audit log records who did it.
  - Upgrade: existing boards gain one column when the controller starts. No card
    is changed and nothing needs doing.
  - Not yet: the native app has no "To check" column.
