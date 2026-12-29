### Added

- **Agent lists (tsk-gs5qe4)**: one running to-do list per agent, kept for good. It gives every request to an agent one place that survives restarts and shows what was done with it.
  - Where: `/api/agents/{id}/list` for one agent, `/api/projects/{id}/agent-lists` for a project. There is no screen for it yet, on desktop or mobile.
  - How: an agent adds, changes and reorders the items on its own list with its own token, one at a time or several in one request, all or none. Every change sends the `version` it is based on as `base_version`; an old one gets 409 with the present item.
  - An item is `open`, `working`, `asks`, `done` or `dropped`. `done` needs proof and `dropped` needs a reason (422 otherwise); both can be corrected while the item is in that state, and the earlier words stay in the history.
  - The person's own words are written once and never changed. Nothing is deleted: every change is kept in a history table.
  - Who sees what: an agent only its own list, a person the lists of their own agents, an admin all. A project shows only that project's items, only of agents that are in it now, and only of agents the asker may see. An agent that leaves keeps its items on its own list. An agent cannot open the project view.
  - Every change is sent as an event to the person who owns the agent, and as a line to taOSmd when that is reachable.
  - Upgrade: the tables are added to `todo.db` at the first start; the existing To do and the lists of a project are not touched.

### Changed

- `GET /api/events` gives a person who is no admin only the events addressed to them, and `limit` counts only those. Admins still get the whole trace.
- `POST /api/projects/{id}/members` stores an agent that is only in the registry under its canonical id, also when its handle was sent, and no longer adds an agent a second time under another spelling. Scripts should use the `member_id` of the answer; removing a member and setting the lead accept the handle as before. Existing members keep working without a migration.
