# Native Projects app: Members tab (agent manual)

## Launch

    taos-projects --project <project id> --tab members

Tab id: `members`. Only built today: a tab that is not built opens the default tab and logs one line.

## What an agent can and cannot do here

- The app signs in with a person's session. It has no flag for an agent token.
- Reading one project (`GET /api/projects/{id}`), which the app does for every tab, is for a signed-in person today and refuses agent tokens. Agents use the task routes their scopes allow (`project_tasks`).
- Signing out, or a session that ends by itself, makes the app forget the project, the cards, the members and every tab page. Launch flags that were in use are dropped with them; a launch made while signed out is kept for whoever signs in next.

### Agent‑visible routes (the tab queries these)

| Route | Method | Purpose | Auth |
|---|---|---|---|
| `GET /api/agents` | GET | List all agents in the system (for framework chips and rename lookups) | Session |
| `GET /api/agents/registry` | GET | List registry entries (for member names and display names) | Session |
| `PATCH /api/agents/registry/{canonical_id}` | PATCH | Rename an agent's `display_name` via canonical id | Session / owner token |
| `PATCH /api/projects/{id}/lead` | PATCH | Set or clear the project's exclusive lead | Session / owner token |
| `PATCH /api/projects/{id}/canvas/permissions/{agent}` | PATCH | Set canvas read/write permissions for an agent | Session / owner token |
| `GET /api/projects/{id}/members` | GET | List project members (for the tab's member list) | Session |
| `POST /api/projects/{id}/members` | POST | Add a new member (native/clone/human kind) | Session |

- **Agent tokens are refused** on all the above routes: existence‑hiding 404 is returned for
  non‑owner/non‑admin tokens. An agent holding `project_tasks` scope cannot read project
  members, set the lead, or change canvas permissions. The tab disables agent‑only controls
  when the signed‑in user is not the project owner or an admin.

### What agents see in the UI

- Member list: agents appear with their `@handle`, kind label, and status badge.
- Framework chip: shown for agents, displaying the framework name (e.g. "Agent", "Clone").
- Rename control: only shown for agents (identified by `member_kind` = "native" or "clone").
  The canonical id (member_id) is used for the PATCH /api/agents/registry/{id} call; the
  handle (`@...`) remains unchanged and is shown alongside the new name.
- Canvas permissions: only shown for agents. Two toggles: "Can read canvas" and "Can edit canvas".
  The rule "edit without see is not offered" means the edit toggle is disabled when read is off.
- Lead selector: shown for the project owner/admin. A dropdown or chips to set/clear the lead.
  Setting a new lead atomically clears the previous one.

### Buttons and controls disabled for agents

- Rename: hidden for non‑agent members (people, human kind)
- Canvas read/toggle: hidden for non‑agent members
- Lead selector: hidden for non‑owner/session users
- Invite button: shown only for owner/admin (the `canManage` engine property gates it)