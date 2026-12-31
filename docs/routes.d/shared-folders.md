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
- `POST /api/shared-folders/{id}/access` -- `{member_type, member_id}` or `{agent_name}`, `permission`, `subfolder?`, `owner?`; needs control of an agent that is added. The devices follow at once; when incus did not bring them in line the member change stands but the answer is `502` with a clear sentence and `still_attached` naming the containers.
- `DELETE /api/shared-folders/{id}/access/{type}/{member_id}` or `.../access/{agent_name}` -- owner or administrator; same `502` + `still_attached` when the devices did not follow.
- `PUT /api/shared-folders/{id}/owner` -- `{username}`; administrators only, replaces the owners; the previous owners' agents lose the folder at once.
- `POST /api/shared-folders/{id}/containers` -- `{agent}`; attach the folder into that agent's container as a plain incus disk device `nas-<id>`; owner or administrator. The container is found by the taOS record and its own project, never by a name from the caller. Attach is idempotent: a member change already attached the folder, so this brings the device in line instead of failing. A member with `change` in one folder gets the share read only and writes through the API; the answer says so. A container on another computer, one that is privileged, or one whose `raw.idmap` does not map container root to the taOS user (whole-line compare) is refused (`409`) with a clear sentence and nothing is attached.
- `DELETE /api/shared-folders/{id}/containers/{agent}` -- detach it; owner or administrator. A denied or failed detach is loud: the right counts as still there and the controller tries again (5 s, 30 s, 2 min, then every 10 min); nothing is reported removed before incus says the device is gone. A folder taken out by hand stays out (the member row records it) until an attach clears it.
- Binning, restoring and renaming bring the devices in line too: a folder in the bin is mounted nowhere, a renamed share's device moves to the new name (no second link).
- The member list (`GET /api/shared-folders/{id}/access`) shows, for each agent member, what incus HAS (`attached`) and, when it is not as it should be, why (`not_attached_because`): another person's agent, no live record, no container on this computer, a container that more than one agent could mean, another computer, no root mapping, taken out by hand, or what incus refused. A folder that could not be taken out, or not be made read only, stays `attached: true` with the reason.
- The container of an agent is found by the name taOS gave the agent, never by its display name. Suspending or revoking an agent takes every shared folder out of its container, making it active again puts them back; when a container did not follow, the answer has `shared_folders` with a clear sentence and the controller tries again.
- `POST /api/shared-folders` with `agents` answers `502` like a member change when a container did not follow; the folder exists and the answer has its `id`.
