### Added

- Agents: changing an agent's handle (its readable alias, e.g. @taOS-dev) through the registry now notifies the agent. The controller emits one agent.alias.changed event to the agent's canonical id, which lands in its agent_messages so it adopts the new alias on its next poll. The event carries the old and new handle. A display-name change still raises the human "Agent renamed" notification, and a failed notification never turns a successful update into an error.
