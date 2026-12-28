# Projects: Members tab

The project's people and agents, with the lead, agents' names and their canvas rights. Invites and removals are
in the Members dialog, which the Members button above the tabs opens; the tab does not repeat them.

A wide window shows the list and the chosen member side by side. A phone shows the list, and the member opens as
its own page with Back. The controls show what the controller holds: a refused change changes nothing on screen
and a line above says why.

## Routes

| Operation | Method | Path |
|---|---|---|
| Who is asking, who owns the project | GET | /api/auth/me, /api/projects/{id} |
| Members | GET | /api/projects/{id}/members |
| Names, frameworks and states | GET | /api/agents/registry |
| Set or clear the lead | PATCH | /api/projects/{id}/lead |
| Canvas rights | PATCH | /api/projects/{id}/canvas/permissions/{member} (`can_read_canvas`, `can_edit_canvas`) |
| Rename an agent | PATCH | /api/agents/registry/{canonical id} (`display_name`) |

## Keys

- `Tab` - through the list, the row's lead button and the details
- Up and Down - move in the list; `Enter` or `Space` opens the member
- `Esc` - close the details
- `Enter` in the name field - save the name

## Rules

- A person has no rename, framework or canvas controls.
- Editing the canvas needs reading it: the edit box is off until read is on, and taking read away takes edit too.
- A project has one lead at most.
- Renaming changes the agent's display name everywhere; the handle stays.
- An agent that is not in the registry is shown under its id and cannot be renamed.

## Not here yet

- Inviting and removing members from the tab itself (the Members dialog does both).
