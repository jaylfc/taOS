### Added

- Agent registry status transitions and membership additions now publish an OS-level event (agent.status_changed / agent.registered) from the state-change layer, so every path including agent-driven ones announces them (jaylfc/taOS#2094 follow-up; new tinyagentos/agents_events.py helper, best-effort post-commit emits).
