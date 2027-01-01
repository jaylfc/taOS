### Added

- Native Agents now reads the unified agent directory (`GET /api/agents/directory` via `agents.directory`) so both deployed and outside agents appear in the list, displays `shown_name` when set, hides Start/Stop/Restart buttons for outside agents, keeps the last list on `incomplete` answers, updates live on `agents.view.changed`, and falls back to `agents.list` on older controllers returning 404 (401 and 503 surface directly).
