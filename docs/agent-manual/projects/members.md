# Native Projects app: Members tab (agent manual)

## Launch

    taos-projects --project <project id> --tab members

Tab id: `members`. Only built today: a tab that is not built opens the default tab and logs one line.

## What an agent can and cannot do here

- The app signs in with a person's session. It has no flag for an agent token.
- Every route the tab uses is for a signed-in person: the project's owner or an admin. An agent with the
  `project_tasks` scope cannot read the members, set the lead or change canvas rights. Agents use the task routes
  their scopes allow.
- Signing out, or a session that ends by itself, makes the app forget the project, the members and every tab page.

## Routes the tab uses

| Route | Purpose |
|---|---|
| `GET /api/projects/{id}/members` | the members, with lead and canvas rights |
| `GET /api/agents/registry` | names, frameworks and states |
| `PATCH /api/projects/{id}/lead` `{"member_id": id or null}` | set or clear the one lead |
| `PATCH /api/projects/{id}/canvas/permissions/{member}` `{"can_read_canvas", "can_edit_canvas"}` | canvas rights |
| `PATCH /api/agents/registry/{canonical_id}` `{"display_name"}` | rename an agent; the handle stays |

## What the person sees

- One row per member: name, handle, kind, "Project lead", and a button to make or clear the lead.
- The chosen member: state, framework, and for an agent the display name and two canvas boxes (edit needs read).
- A person has no rename or canvas controls. Invites and removals are in the Members dialog above the tabs.
- A refused change shows the controller's reason and changes nothing.
