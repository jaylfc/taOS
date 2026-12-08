### Fixed

- Agent owners keep reading their own agent chat: agent chats created before channel reads checked membership list a placeholder member, so the agent's owner is now recorded on each (stamped at start-up for existing installs and on new agents), and chat search finds them too.
- Person memory routes refuse per-agent tokens, so an agent token can no longer read or write a person's memory.

### Security

- Agent tokens expire after 30 days and renew through the registry refresh route (a lapsed token can still renew for 14 days); the OS agent's token file renews at half of its life. Agents can opt in to a memory shelf their owner may read.

### Fixed

- A revoked or suspended OS agent stays revoked: the hourly token renewal no longer registers a new identity or rewrites the token file for it.
- Archiving or deleting an agent now removes its memory shelf grants, and a new agent reusing the same name no longer inherits the old agent's archived chat.
- An old agent token with no expiry can no longer be renewed forever; it counts as expiring a normal lifetime after it was issued.

### Security

- The memory-read opt-in routes now require the agent's owner or an admin, like the other agent settings routes.
