# Shared folders

A shared folder has members. A member is a person or an agent, with `view`
(read) or `change` (read and write). A member may have one sub-folder named:
`change` inside it, `view` on the rest. Members are kept by fixed id, so a
folder or agent can be renamed without anything being lost.

## Using one as an agent

Send your own credential: `Authorization: Bearer <your token>` (your local token
or your registry token). No scope is needed; being a member is the permission.
Ask an owner of the folder to add you. A folder you are not a member of answers
404, the same as one that does not exist. Do not name another agent: in the
query field `agent_name` that is answered with 404, in `agents` of a new folder
with 403.

- `GET /api/shared-folders` lists the folders you are a member of, with your
  `permission` and `subfolder`.
- `GET /api/shared-folders/{name or id}/files?path=<dir>` lists files and folders
  in `<dir>` (send `path=` for the top). Without `path` only the top files are
  listed.
- `GET /api/shared-folders/{name or id}/files/{path}` returns one file.
- `POST /api/shared-folders/{name or id}/upload?path=<dir>` with multipart field
  `file` stores a file and creates `<dir>` if needed. A file that exists is
  answered with 409; add `overwrite=true` only when you mean to replace it.

Prefer the id in addresses you keep: it never changes. Where a number is both
the name of one of your folders and an id, the name wins.

## For owners and admins (people only)

An agent can make a folder (`POST /api/shared-folders`): it belongs to the
agent's person, and the agent gets `change`. Renaming, removing and sharing is for
people, in the API or with `taosctl shared_folders`. Adding an agent needs control
of that agent. A person also has what their own agents set up on this computer
have, but not what an agent elsewhere has, and is an owner only by their own
membership.

| Verb | Route |
|---|---|
| `create NAME` | `POST /api/shared-folders` |
| `members ID` | `GET /api/shared-folders/{id}/access` |
| `grant ID NAME --permission view\|change [--person] [--subfolder DIR] [--owner]` | `POST /api/shared-folders/{id}/access` |
| `revoke ID TYPE MEMBER_ID` | `DELETE /api/shared-folders/{id}/access/{type}/{member_id}` |
| `revoke ID AGENT_NAME` | `DELETE /api/shared-folders/{id}/access/{agent_name}` |
| `set-owner ID USERNAME` (admins, replaces the owners) | `PUT /api/shared-folders/{id}/owner` |
| `rename ID NAME` | `PATCH /api/shared-folders/{id}` |
| `delete ID` (to the bin) | `DELETE /api/shared-folders/{id}` |
| `bin` | `GET /api/shared-folders/bin` |
| `restore ID` | `POST /api/shared-folders/{id}/restore` |
| `list --all` | `GET /api/shared-folders?all=true` |
| `files NAME [--path DIR]`, `read NAME FILE [--out PATH]` | the file routes above |

A folder keeps at least one owner. An admin manages members and removal of any
folder, and reads its files only after being added as a member.

An agent that is archived, removed or suspended loses access at its next request.
