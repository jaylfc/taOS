### Added

- Agent lists step 2 (tsk-2g3oow): four MCP tools (`list_show`, `list_add`, `list_change`, `list_order`) and a `taosctl lists` command group let an agent work its own running list; the agent is always the one signed in, a made-up extra argument is refused, `done` needs proof and `dropped` needs a reason, and the old `todo_` tools stay as they are.
- The list rule is written into `AGENTS.md` for OpenClaw and Hermes agents when taOS deploys their container (also with `memory_mode: framework` and when the taosmd rules are unavailable). Upgrade note: agents that are already deployed do not get it until they are deployed again, and other frameworks, and the built-in taOS agent, are not given the rule in their instructions (the tool descriptions state only what each call needs); the list tools and the manual chapter are the same for them. A file with unpaired rule markers is left as it is and a warning is logged.
- An answered question sets its asked item back to `open`; an item changed meanwhile is not overwritten. `list_add` and `list_change` take an optional `question_id`; only a question the agent itself asked is accepted (a matching display name or handle does not count), so the answered-question reopen closes through the tools.
- Every change made with the list tools, and every item reopened by an answer, tells the owner (`agent.list.changed`) and taOSmd, like the list routes do. An answer the asking agent records itself reopens its item too.
- The list tools work for a natively signed-in agent, and a configured agent name spelled like another agent's id reaches only its own list.
- `request_decision` records a signed-in agent as the asker from its credential (its registry id); a `from_agent` argument from an agent is ignored. People keep naming the asker as before.
- `taosctl lists order` sends the version each move is based on.

- Questions an agent asks are recorded under its registry id, and every place that shows them (Decisions, the project page, the bell, the lock screen) shows its name. `GET /api/decisions`, one decision and its history carry `from_name` beside `from_agent`.
- Moving an item to `asks` on a question of the agent's own that no longer waits (answered, withdrawn or replaced) returns it as `open`, with `list_change`, with `taosctl lists change` and through the route.
- `list_order` takes all or only some of the ids: those given go on top, the others follow in their present order, and an id given twice is refused.
- The answer to a question is addressed to an active agent with no handle by its registry id on the bus.
- The list rule is appended after whatever an existing `AGENTS.md` holds, without trimming it.

### Fixed

- A failed upload of `AGENTS.md` leaves no temporary copy behind.
- The lock screen no longer shows one agent's question under another agent whose configured name is spelled like the first one's registry id.
