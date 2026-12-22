### Changed
- Search (`GET /api/search`, `taosctl search`): results are limited to the
  signed-in person. A member finds their own agents (and agents shared with
  them), the messages of their own agents, and the shared folders those agents
  have access to. A per-agent token searches as that agent only. Admins and the
  host token search everything, as before. A member's own messages are found
  whether they were addressed to the agent's name, canonical id or handle.
  No migration or restart step beyond the normal update. To let a member's
  agent find a shared folder, give the agent access to it in Shared Folders.
