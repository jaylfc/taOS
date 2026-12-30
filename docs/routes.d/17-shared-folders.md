## Shared folders

A folder belongs to the person who made it. No rights on it answers `404`.

- `GET /api/shared-folders?agent_name=` and `GET /api/shared-folders/{name}/files` -- with access
- `POST /api/shared-folders/{name}/upload` -- with `readwrite` access
- `POST /api/shared-folders` (`{name, description?, agents?}`), `POST /api/shared-folders/{id}/access` (`{agent_name, permission}`) -- needs control of the folder and each agent
- `DELETE /api/shared-folders/{id}[/access/{agent_name}]` -- owner or administrator
- `PUT /api/shared-folders/{id}/owner` (`{username}`) -- administrators, for folders without an owner
