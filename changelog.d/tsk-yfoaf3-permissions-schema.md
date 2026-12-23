### Added

- Agents can now declare a permissions section (filesystem read/write/none, network allow/deny/allowlist with an optional allowlist, clipboard, camera and audio as yes/no). The declaration is recorded on the agent and published in the manifest schema; it is not enforced yet, so nothing about an agent's running behaviour changes.
- Where to find it: the **Permissions** tab in an agent's detail in the Agents app (desktop and mobile), or `PUT /api/agents/{name}/declared-permissions` with the permissions object. Only the agent's owner or an admin can record it: a bound local agent token gets 403 and a registry token gets 401. Fields that were never declared stay "Not declared", and `null` is accepted for any field.
- The network allowlist is edited one entry per line, so an entry containing a comma stays whole, and a recorded list is kept when you change another field.
- The record and the config file change together: the write no longer blocks the server, and if it fails before the file is replaced the previous declaration stays.
