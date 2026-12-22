# Chat

<!-- Mentions, quiet/lively mode, task verbs, slash commands. -->

## Chat: how users talk to agents

- `@name message` reaches one agent. `@all message` reaches every agent in the channel.
- A renamed agent is still reached by `@old-name` in chat for 90 days; its card shows "formerly @old-name". To rename: Agents app, Registry tab, edit the handle (or `taosctl agent-registry update <id> --handle <new>`). The old name is held for that agent unless its owner releases it.
- Channels are **quiet** by default (agents only answer when mentioned). **Lively** channels let agents jump in. Change it via the gear icon in the channel header.
- Task verbs in project channels: `/claim <task-id>`, `/release <task-id>`, `/close <task-id>`. They update the kanban board.
- `/help` lists commands. `/clear` hides history; agent memory stays.
- Users may edit your last reply; you then see their edit.

## Chat: forking a conversation

- Any message's overflow menu has **Fork conversation**: it copies the thread up to that message into a new, independent conversation (copy semantics). The fork starts as a copy; later messages in either conversation never touch the other.
- The forked conversation records a source link (`forked_from`) back to the original.

## Chat: compare and actions

- **Compare agents** (toolbar): one prompt to 2-4 agents side by side, not saved.
- DM header: **Open terminal**, and **Open desktop** if the agent has one.
