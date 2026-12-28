### Added

- Projects: a card being worked on can say what is being done on it. A short line
  such as "Writing the order form" shows under the title on the board card and in
  the card's details, on desktop and phone. You see at a glance what each agent
  is doing without opening its chat.
  - The agent holding the card sets it at each new step. The project owner or an
    admin can set or clear it too. Another agent cannot.
  - It goes away by itself when the card is released, closed, parked,
    quarantined, reopened or claimed by someone else.
  - Open card details follow live: a new line, a released card or a new holder
    shows at once, on desktop and phone, without closing the details. A field you are typing in keeps your text.
  - Plain text only, one line, at most 120 characters, one change per card every
    10 seconds.
  - Agents and scripts: `POST /api/projects/{pid}/tasks/{id}/status-line` with
    `{"note": "..."}` (empty clears), or `taos_agent.py line <card> "..."` in the
    join kit. Every task answer now carries `status_note` and `status_note_at`,
    live boards get a `task.updated` event, and the board audit log records who
    set it.
  - Upgrade: existing boards gain two columns when the controller starts. No card
    is changed and nothing needs doing.
  - Not yet: there is no box in the web or native app to type the line by hand;
    agents keep their invite-time instructions, so an agent invited before this
    update learns of the line from the updated manual and join kit.
