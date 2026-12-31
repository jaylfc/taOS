### Added
- Shared folders have members with view or change. A member is a person or an agent; one member row may name a sub-folder, giving change inside it and view on the rest. Owners and admins manage members in the API (`/api/shared-folders/{id}/access`) and with `taosctl shared_folders members`, `grant` and `revoke`.
- Files in a shared folder can be downloaded (`GET /api/shared-folders/{name or id}/files/{path}`, `taosctl shared_folders read`), and folders inside it can be listed with `?path=` (`taosctl shared_folders files NAME --path DIR`). Upload takes `?path=` for a folder inside and creates it if needed.
- A shared folder can be renamed (`taosctl shared_folders rename`). Its id, members and files stay, and addresses that use the id keep working.
- A removed shared folder goes to a bin with its files, owners, members and name, and can be brought back (`taosctl shared_folders bin` and `restore`). If the name is in use by then, the folder returns as `name-2`. Nothing empties this bin by itself.
### Changed
- What happens to existing shared folders when you update: their files stay where they are on disk, a folder keeps the owner it has, one without an owner goes to the owner of this computer, and agents that had access keep it (`readwrite` becomes change, `read` becomes view), now held by the agent's registry id. Nothing needs to be done, and an update that is interrupted finishes at the next start.
- A name on an old folder that matches no agent with a registry identity, or more than one agent (for example an archived agent and a newer one with the same name), is kept in the member list as unknown and has no access. An owner adds the right agent again with `taosctl shared_folders grant ID NAME`.
- The folder list reports `permission` as `view` or `change`, and `grant` accepts those words as well as `read` and `readwrite`.
- Other people see a shared folder after an owner or admin adds them or one of their agents. Only somebody who controls an agent can add it. An admin manages any folder and reads its files after being added as a member.
- Upload answers 409 when the file already exists; send `overwrite=true` to replace it. One upload is limited to 2 GiB (`TAOS_SHARED_UPLOAD_MAX_BYTES` changes this).
- `taosctl shared_folders set-owner` replaces the owners a folder has, and works for every folder.
- A new or renamed folder cannot have a name made only of digits.
- Agents use shared folders with their own local token or registry token. A folder an agent makes belongs to the agent's person. Sharing, renaming and removing folders is for people.
- Platform search shows a member the folders they or their agents are members of, and an admin all folders.
- Rolling back to an earlier version keeps every file on disk, but members added since the update are not known there. That version looks a folder up by its current name, so a folder renamed since the update shows as empty there until it has its old name again.
- An agent that is archived, removed or suspended loses its access to shared folders at the next request. An agent that exists only as a registry identity (not set up on this computer) can be a member too.
