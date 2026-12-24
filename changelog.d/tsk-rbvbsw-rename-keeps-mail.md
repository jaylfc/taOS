### Added

- Renaming a registry agent no longer loses its mail in taOS chat. For 90 days
  `@old-name` (any letter case) still reaches the same agent, and project
  channels show the new handle at once, with no restart. The agent's id, grants
  and project memberships do not change.
- "formerly @old-name" on the agent's entry in the Agents app (Registry tab) and
  on its card in Messages (View info), in `GET /api/agents/registry`
  (`former_handles`), `GET /api/agents` and the agent directory (`formerly`).
- While it is held, no other agent can register, rename, adopt, activate or
  import into the old handle; the refusal names the agent that had it. The
  owner or an admin can release it early from the Agents app, with
  `DELETE /api/agents/registry/{id}/former-handles/{handle}`, or with
  `taosctl agent-registry release-handle <id> <handle>`.
- Upgrade: one new table is created automatically; nothing to do. Renames made
  before this update were not recorded, so their old names are not redirected.
- Known limits: mentions on the coordination bus are matched by the bus itself
  and are not redirected yet; the native desktop does not show "formerly" yet;
  person usernames are not checked against former handles.
