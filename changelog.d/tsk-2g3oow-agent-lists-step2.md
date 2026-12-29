### Added

- Agent lists step 2 (tsk-2g3oow): four MCP tools (`list_show`, `list_add`, `list_change`, `list_order`) and a `taosctl lists` command group let an agent work its own running list; the agent is always the one signed in, a made-up extra argument is refused, `done` needs proof and `dropped` needs a reason, and the old `todo_` tools stay as they are.
- The list rule is in the instructions of every kind of agent exactly once (a fixed prompt part plus an idempotent `AGENTS.md` splice that keeps a person's own words), and an existing agent gets it at its next start.
- An answered question sets its asked item back to `open`; an item changed meanwhile is not overwritten. `list_add` and `list_change` take an optional `question_id`; only a question the agent itself asked is accepted (a matching display name or handle does not count), so the answered-question reopen closes through the tools.
