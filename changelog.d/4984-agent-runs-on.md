### Added

- taOS knows which machine an agent runs on, so that a paired device can show
  the agent's own live coding session. taOS notes it when it makes a container
  for an agent. Cluster, Devices, "Agents run on" shows it and lets the owner
  change or remove it; what the owner chose is never set again by taOS. An agent
  or a machine cannot set it, and equal names mean nothing.
- `/api/device/v1/coding-sessions` fills `agent_id` when it is certain, and adds
  `agents`. Agents in `/api/device/v1/state` have `ids` and `last_seen`, and one
  with a live session is listed even when it has not posted for a week.
- When several agents share one machine, each can be linked to the folder it works
  in, so that every one of them shows its own session. A session that comes from
  another folder, or from a home folder, is never taken for the agent's.
- `python -m tinyagentos.coding_live.link_agent` links an agent to a managed
  container that was made earlier.
