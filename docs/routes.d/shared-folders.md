## Shared folders

A folder has members, people and agents, with `view` or `change`; owners and administrators manage it. A folder the caller has no right to answers `404`, like one that does not exist. Rules: `docs/agent-manual/repo/27-shared-folders.md`.

- `GET /api/shared-folders?agent_name=&all=` -- folders the caller may view; `all=true` adds the ones they manage
- `POST /api/shared-folders` -- `{name, description?, agents?}`; needs control of each agent; an agent makes it for its person
- `PATCH /api/shared-folders/{id}` -- `{name?, description?}`; owner or administrator
- `DELETE /api/shared-folders/{id}` -- to the bin; owner or administrator
- `GET /api/shared-folders/bin` -- folders in the bin the caller may bring back
- `POST /api/shared-folders/{id}/restore` -- out of the bin; owner or administrator
- `GET /api/shared-folders/{name or id}/files?path=` -- members; with `path` folders too
- `GET /api/shared-folders/{name or id}/files/{path}` -- one file; members
- `POST /api/shared-folders/{name or id}/upload?path=&overwrite=` -- members with `change`; `409` when the file exists
- `GET /api/shared-folders/{id}/access` -- the members; owner or administrator
- `POST /api/shared-folders/{id}/access` -- `{member_type, member_id}` or `{agent_name}`, `permission`, `subfolder?`, `owner?`; needs control of an agent that is added
- `DELETE /api/shared-folders/{id}/access/{type}/{member_id}` or `.../access/{agent_name}` -- owner or administrator
- `PUT /api/shared-folders/{id}/owner` -- `{username}`; administrators only, replaces the owners
