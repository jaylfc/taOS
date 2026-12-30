## Shared folders

A folder belongs to the person who made it. No rights on a folder answers `404`, like a folder that does not exist.

- `GET /api/shared-folders?agent_name=` -- folders the caller has rights on
- `POST /api/shared-folders` -- `{name, description?, agents?}`; needs control of each agent
- `GET /api/shared-folders/{name}/files` -- owner, administrator, or an agent with access (and its person)
- `POST /api/shared-folders/{name}/upload` -- the same, with `readwrite` access
- `POST /api/shared-folders/{id}/access` -- `{agent_name, permission}`; needs control of the folder and the agent
- `DELETE /api/shared-folders/{id}/access/{agent_name}` -- folder owner or administrator
- `DELETE /api/shared-folders/{id}` -- folder owner or administrator
- `PUT /api/shared-folders/{id}/owner` -- `{username}`; administrators only, for folders made before owners were recorded
