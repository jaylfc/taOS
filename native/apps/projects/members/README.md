# Projects: Members tab

The Members tab shows the project's members (people and agents), open invites, and provides
actions to manage them. It also allows setting the project lead, renaming agents via their
canonical id, and adjusting canvas read/edit permissions for agents.

## Routes

| Operation | Method | Path | Description |
|---|---|---|---|
| List members | GET | /api/projects/{id}/members | Show members of a project (owner/admin only) |
| Add member | POST | /api/projects/{id}/members | Add a member (native/clone/human kind) |
| Set lead | PATCH | /api/projects/{id}/lead | Set or clear the project lead (owner/admin only) |
| Canvas permissions | PATCH | /api/projects/{id}/canvas/permissions/{agent} | Set canvas read/edit permissions for an agent |
| Rename agent | PATCH | /api/agents/registry/{id} | Update an agent's display_name via canonical id |

## Keys

- `Ctrl+PageUp` / `Ctrl+PageDown` - move between tabs
- `Ctrl+1` to `Ctrl+9` - pick a tab directly
- Left/Right arrow - move along the tab row
- `Esc` - close dialogs/sheets, go back
- `Tab` - cycle focus through interactive elements
- Arrow keys - move within lists and controls

## Parity Table

| Web Feature | Native State | Note |
|---|---|---|
| Members list with names, handles, kind, status | ✅ Shown | Via MembersList.qml, joined with agent registry |
| Set / clear project lead | ✅ Supported | One lead per project, shown with star glyph |
| Rename agent (display_name) | ✅ Supported | Uses canonical id; handle stays unchanged |
| Canvas: can read | ✅ Supported | For agents only; people have no control |
| Canvas: can edit | ✅ Supported | For agents only; requires can_read first |
| Invite agent flow | ✅ Supported | InviteForm.qml, link + PIN shown |
| Member details page | ✅ Supported | MemberDetails.qml, opens as page/sheet on phone |
| External agent display | ✅ Shown | Via registry handle/display_name |

## Known Limits

- People (member_kind="human") have no rename, canvas, or framework controls
- Canvas `edit` without `read` is not offered (per rules)
- Lead is exclusive per project; only one lead allowed at a time
- Rename changes display_name globally in the registry; the handle is preserved