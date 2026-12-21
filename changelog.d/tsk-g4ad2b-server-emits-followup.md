### Added

- The Agents app now updates on its own when an agent is added, removed or changes status (jaylfc/taOS#2094, tsk-g4ad2b), on desktop and mobile. Changes made by people, by agents and by a deploy all announce, through the event kinds `agent.created`, `agent.status_changed` and `agent.deleted` on `GET /api/os/events` and `GET /api/events/stream`. Only the agent's owner and admins receive them, and the events carry no agent details: subscribers refetch `GET /api/agents` or `GET /api/agents/registry`. Archive and restore are not announced yet. Nothing to migrate.
