### Fixed

- Agent owners keep reading their own agent chat: agent chats created before channel reads checked membership list a placeholder member, so the agent's owner is now recorded on each (stamped at start-up for existing installs and on new agents), and chat search finds them too.
- Person memory routes refuse per-agent tokens, so an agent token can no longer read or write a person's memory.

### Security

- Agent tokens expire after 30 days and renew through the registry refresh route (a lapsed token can still renew for 14 days); the OS agent's token file renews at half of its life. Agents can opt in to a memory shelf their owner may read.
